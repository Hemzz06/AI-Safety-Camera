"""Run real inference and timestamp pipeline diagnostics on benchmark clips, without labels."""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import cv2

from app.config import settings
from app.database.repository import IncidentRepository, VideoSessionRepository
from app.services.event_verifier import TimestampEventVerifier
from app.services.fire_smoke_detector import FireSmokeDetector
from app.services.timestamp_sampling import TimestampAwareSampler
from app.tools.evaluate_temporal_pipeline import _derive_time_policy, _timestamp_pass
from app.tools.evaluate_fire_smoke import PROJECT_ROOT

VIDEO_IDS = ("testneg03.809", "testpos10.826", "testpos11.827", "testpos12.828", "testpos13.829")


def _annotate(frame, detections, path, frame_number, timestamp):
    image=frame.copy()
    colors={"fire":(0,0,255),"smoke":(0,165,255)}
    for detection in detections:
        x1,y1,x2,y2=[int(round(float(v))) for v in detection["bbox"]]
        color=colors.get(detection["category"],(0,255,0))
        cv2.rectangle(image,(x1,y1),(x2,y2),color,2)
        cv2.putText(image,f"{detection['category']} {detection['confidence']:.2f}",(x1,max(18,y1-5)),cv2.FONT_HERSHEY_SIMPLEX,.5,color,2)
    cv2.putText(image,f"decoded frame {frame_number} | PTS {timestamp}",(8,22),cv2.FONT_HERSHEY_SIMPLEX,.55,(255,255,255),2)
    path.parent.mkdir(parents=True,exist_ok=True)
    if not cv2.imwrite(str(path),image): raise OSError(f"Could not write {path}")


def validate(benchmark_dir: Path, output_dir: Path, *, frame_stride=5,
             min_observations=8, verification_window_frames=30):
    manifest=list(csv.DictReader((benchmark_dir/"benchmark_manifest.csv").open(encoding="utf-8-sig",newline="")))
    selected={row["source_video_id"]:row for row in manifest if row["source_video_id"] in VIDEO_IDS}
    if set(selected)!=set(VIDEO_IDS): raise ValueError("Benchmark manifest is missing one or more requested video IDs")
    checkpoint=Path(settings.fire_smoke_model_path)
    if not checkpoint.is_absolute(): checkpoint=PROJECT_ROOT/checkpoint
    checkpoint=checkpoint.resolve()
    detector=FireSmokeDetector.load(checkpoint,input_size=settings.person_model_input_size,
                                    confidence_threshold=settings.fire_smoke_confidence_threshold)
    results=[]
    output_dir.mkdir(parents=True,exist_ok=True)
    annotated_dir=output_dir/"annotated_diagnostics"
    for index,video_id in enumerate(VIDEO_IDS,1):
        path=Path(selected[video_id]["video_path"])
        if not path.is_file(): raise FileNotFoundError(path)
        profile,timestamps=_timestamp_pass(path)
        policy=_derive_time_policy(timestamps,frame_stride=frame_stride,
                                   verification_window_frames=verification_window_frames,
                                   nominal_fps=profile.get("fps"))
        if policy["elapsed_sample_interval_seconds"] is None:
            raise ValueError(f"No valid PTS interval available for {video_id}; cannot derive an elapsed sampler")
        modes={}
        for mode in ("frame_stride","elapsed_time"):
            session_id=f"irregular-{index}-{mode}-{uuid.uuid4()}"
            stamp=datetime.now(timezone.utc).isoformat()
            with tempfile.TemporaryDirectory(prefix="irregular-ts-check-") as temp:
                db=Path(temp)/"isolated.sqlite3"
                sessions=VideoSessionRepository(db); incidents=IncidentRepository(db)
                sessions.create({"session_id":session_id,"source_filename":path.name,"video_path":str(path),
                                 "status":"processing","created_at":stamp,"updated_at":stamp,
                                 "progress":0.0,"last_detections":[]})
                sampler=TimestampAwareSampler(frame_stride=frame_stride,
                    elapsed_interval_seconds=(policy["elapsed_sample_interval_seconds"] if mode=="elapsed_time" else None),
                    large_gap_threshold_seconds=policy["large_pts_gap_threshold_seconds"])
                capture=cv2.VideoCapture(str(path)); frame=0; decoded=sampled=0; counts={"fire":0,"smoke":0}
                inference_seconds=0.0; detections=[]; annotated=set()
                if not capture.isOpened(): raise OSError(f"OpenCV could not open {path}")
                try:
                    while True:
                        ok,image=capture.read()
                        if not ok: break
                        frame+=1; decoded+=1; ts=timestamps[frame-1]
                        if not sampler.observe(frame,ts):
                            sessions.record_frame_timestamp(session_id,frame,ts["timestamp_seconds"],
                                ts["timestamp_source"],ts["timestamp_status"],ts["timestamp_value_text"])
                            continue
                        started=time.perf_counter(); found=detector.detect(image,frame_number=frame)
                        inference_seconds+=time.perf_counter()-started; sampled+=1
                        for item in found:
                            item.update({"timestamp_seconds":ts["timestamp_seconds"],
                                "timestamp_source":ts["timestamp_source"],"timestamp_status":ts["timestamp_status"],
                                "timestamp_value_text":ts["timestamp_value_text"],
                                "coordinate_space":"original_decoded_frame_pixels"})
                            if item["category"] in counts: counts[item["category"]]+=1
                        detections.extend(found)
                        sessions.record_frame(session_id,frame_number=frame,detections=found,progress=0,
                            frames_processed=frame,person_detection_count=0,fire_detection_count=counts["fire"],
                            smoke_detection_count=counts["smoke"],updated_at=datetime.now(timezone.utc).isoformat(),
                            timestamp_seconds=ts["timestamp_seconds"],timestamp_source=ts["timestamp_source"],
                            timestamp_status=ts["timestamp_status"],timestamp_value_text=ts["timestamp_value_text"])
                        if found and len(annotated)<12:
                            out=annotated_dir/video_id/f"{mode}_frame_{frame:06d}.jpg"
                            _annotate(image,found,out,frame,ts["timestamp_value_text"]); annotated.add(frame)
                    capture.release()
                finally: capture.release()
                sessions.set_status(session_id,"completed",updated_at=datetime.now(timezone.utc).isoformat(),progress=1)
                raw=sessions.detection_records(session_id)
                verifier=TimestampEventVerifier(min_observations=min_observations,
                    verification_duration_seconds=policy["verification_duration_seconds"],
                    max_gap_seconds=policy["maximum_gap_seconds"],
                    consolidation_gap_seconds=policy["consolidation_gap_seconds"])
                incidents_created=verifier.verify(session_id,raw,incidents)
                events=[]
                for incident,_ in incidents_created:
                    evidence_ids=incidents.supporting_detection_ids(incident["incident_id"])
                    evidence=[item for item in raw if item["detection_id"] in evidence_ids]
                    events.append({"category":incident["category"],"evidence_reference":incident["evidence_reference"],
                                   "supporting_detection_ids":evidence_ids,
                                   "supporting_frame_numbers":[item["frame_number"] for item in evidence],
                                   "supporting_timestamps":[item["timestamp_seconds"] for item in evidence]})
                # Reopen all repositories to prove rows/events survive process-local service recreation.
                persisted=VideoSessionRepository(db).detection_records(session_id)
                reopened_incidents=IncidentRepository(db)
                repeated=TimestampEventVerifier(min_observations=min_observations,
                    verification_duration_seconds=policy["verification_duration_seconds"],
                    max_gap_seconds=policy["maximum_gap_seconds"],
                    consolidation_gap_seconds=policy["consolidation_gap_seconds"]).verify(session_id,persisted,reopened_incidents)
                modes[mode]={"sampled_frames":sampled,"sampled_frame_numbers":sampler.summary()["sampled_frame_numbers"],
                    "sampling":sampler.summary(),"raw_detection_count":len(raw),"raw_detection_counts":counts,
                    "raw_detections":raw,"timestamp_verified_events":events,
                    "persisted_raw_detection_count_after_reopen":len(persisted),
                    "event_count_after_reverify":len(repeated),"duplicate_created_after_reopen":any(created for _,created in repeated),
                    "inference_seconds":round(inference_seconds,6)}
        results.append({"video_id":video_id,"video_path":str(path.resolve()),"labels_used":False,
            "profile":profile,"timestamp_records":timestamps,"derived_policy":policy,
            "frame_stride":modes["frame_stride"],"elapsed_time":modes["elapsed_time"]})
    report={"schema_version":1,"purpose":"Pipeline validation only; benchmark annotations and source-folder categories were not used as labels.",
        "model_path":str(checkpoint),"class_name_to_id":detector.class_ids,"confidence_threshold":detector.confidence_threshold,
        "thresholds_source":"per-clip elapsed interval uses existing frame stride divided by reported FPS; verifier duration uses existing frame window divided by reported FPS; median positive PTS step is fallback only; no production settings changed",
        "frame_stride":frame_stride,"min_observations":min_observations,"verification_window_frames":verification_window_frames,
        "videos":results,"limitations":["No accuracy metrics are reported; the clips are unreviewed.",
        "Timestamp precision is limited to OpenCV CAP_PROP_POS_MSEC, not original integer container PTS.",
        "Temporary database is deleted after each sampler mode; repository recreation was verified before cleanup."]}
    (output_dir/"irregular_timestamp_validation.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    with (output_dir/"irregular_timestamp_validation.csv").open("w",newline="",encoding="utf-8") as stream:
        cols=["video_id","width","height","fps","duration_seconds","decoded_frames","incomplete","timestamp_status_counts",
          "median_pts_step_seconds","derived_sample_interval_seconds","derived_verification_window_seconds","derived_max_gap_seconds",
          "frame_stride_sample_count","elapsed_sample_count","large_gap_count","large_gap_details_json",
          "frame_raw_fire","frame_raw_smoke","elapsed_raw_fire","elapsed_raw_smoke",
          "frame_timestamp_events","elapsed_timestamp_events","frame_persisted_count","elapsed_persisted_count",
          "frame_duplicate_after_reopen","elapsed_duplicate_after_reopen","frame_inference_seconds","elapsed_inference_seconds"]
        w=csv.DictWriter(stream,fieldnames=cols);w.writeheader()
        for v in results:
            p=v["profile"]; d=v["derived_policy"]; a=v["frame_stride"]; b=v["elapsed_time"]
            w.writerow({"video_id":v["video_id"],"width":p["width"],"height":p["height"],"fps":p["fps"],
              "duration_seconds":p["duration_seconds"],"decoded_frames":p["decoded_frame_count"],"incomplete":p["incomplete"],
              "timestamp_status_counts":json.dumps(p["timestamp_status_counts"]),"median_pts_step_seconds":d["median_pts_step_seconds"],
              "derived_sample_interval_seconds":d["elapsed_sample_interval_seconds"],
              "derived_verification_window_seconds":d["verification_duration_seconds"],"derived_max_gap_seconds":d["maximum_gap_seconds"],
              "frame_stride_sample_count":a["sampled_frames"],"elapsed_sample_count":b["sampled_frames"],
              "large_gap_count":len(b["sampling"]["large_pts_gaps"]),"large_gap_details_json":json.dumps(b["sampling"]["large_pts_gaps"]),
              "frame_raw_fire":a["raw_detection_counts"]["fire"],"frame_raw_smoke":a["raw_detection_counts"]["smoke"],
              "elapsed_raw_fire":b["raw_detection_counts"]["fire"],"elapsed_raw_smoke":b["raw_detection_counts"]["smoke"],
              "frame_timestamp_events":len(a["timestamp_verified_events"]),"elapsed_timestamp_events":len(b["timestamp_verified_events"]),
              "frame_persisted_count":a["persisted_raw_detection_count_after_reopen"],
              "elapsed_persisted_count":b["persisted_raw_detection_count_after_reopen"],
              "frame_duplicate_after_reopen":a["duplicate_created_after_reopen"],"elapsed_duplicate_after_reopen":b["duplicate_created_after_reopen"],
              "frame_inference_seconds":a["inference_seconds"],"elapsed_inference_seconds":b["inference_seconds"]})
    md=["# Irregular timestamp pipeline validation","",
      "Pipeline diagnostics only; benchmark categories and labels were not read as ground truth. No accuracy claims are made.",
      f"- Model: `{checkpoint}`; classes: `{detector.class_ids}`; confidence threshold: {detector.confidence_threshold}.",
      f"- Existing settings: frame stride {frame_stride}, minimum observations {min_observations}, frame window {verification_window_frames}.",
      "- Per-video temporal values derive from median positive adjacent PTS steps; they are validation settings only.","",
      "| Video | Actual size | Decoded | Median step | Stride/elapsed samples | PTS gaps over threshold | Raw detections fire/smoke (stride vs elapsed) | Events (stride vs elapsed) | Persistence/restart |",
      "|---|---|---:|---:|---:|---:|---|---:|---|"]
    for v in results:
        p=v["profile"];d=v["derived_policy"];a=v["frame_stride"];b=v["elapsed_time"]
        md.append(f"| {v['video_id']} | {p['width']}x{p['height']} | {p['decoded_frame_count']} | {d['median_pts_step_seconds']} s | {a['sampled_frames']}/{b['sampled_frames']} | {len(b['sampling']['large_pts_gaps'])} | {a['raw_detection_counts']['fire']}/{a['raw_detection_counts']['smoke']} vs {b['raw_detection_counts']['fire']}/{b['raw_detection_counts']['smoke']} | {len(a['timestamp_verified_events'])}/{len(b['timestamp_verified_events'])} | {a['persisted_raw_detection_count_after_reopen']}/{b['persisted_raw_detection_count_after_reopen']} rows; duplicate create={a['duplicate_created_after_reopen']}/{b['duplicate_created_after_reopen']} |")
        if b["sampling"]["large_pts_gaps"]:
            md.append(f"  - Large PTS gap examples: `{json.dumps(b['sampling']['large_pts_gaps'][:5])}`")
    md += ["","## Timestamp checks","",
      "JSON records every profiler timestamp with its one-based decoded frame number, raw precision text, source/status, and original pixel coordinate-space marker on detections. Sampler and verifier results retain those associations. Invalid timestamp cases are covered by tests; actual clips contain their observed timestamp anomalies.",
      "","## Limitations","","- The benchmark videos are unreviewed for the current fire/smoke label fields. Results are detector/pipeline behavior only, not accuracy.",
      "- OpenCV `CAP_PROP_POS_MSEC` cannot expose original container integer PTS/time-base; precision is limited to the decoder API.",
      "- No video, checkpoint, confidence threshold, production DB, or frozen evaluation file was changed.",
      "- Annotated example frames, where produced, are under `annotated_diagnostics/<video_id>/`."]
    (output_dir/"irregular_timestamp_validation.md").write_text("\n".join(md)+"\n",encoding="utf-8")
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark-dir",type=Path,required=True)
    parser.add_argument("--output-dir",type=Path,required=True)
    parser.add_argument("--frame-stride",type=int,default=5)
    parser.add_argument("--min-observations",type=int,default=8)
    parser.add_argument("--verification-window-frames",type=int,default=30)
    args=parser.parse_args(argv)
    result=validate(args.benchmark_dir,args.output_dir,frame_stride=args.frame_stride,
                    min_observations=args.min_observations,verification_window_frames=args.verification_window_frames)
    print(f"Validated {len(result['videos'])} videos; reports in {args.output_dir.resolve()}")
    return 0


if __name__=="__main__": raise SystemExit(main())
