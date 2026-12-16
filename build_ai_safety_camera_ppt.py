from pathlib import Path
from pptx import Presentation

src = Path(r'C:\Users\Welcome\Downloads\BCI586 MINI Project Template.pptx')
out = Path(r'D:\AI_Safety_Camera\AI_Safety_Camera_Mini_Project.pptx')
prs = Presentation(str(src))

title = 'AI Safety Camera'
team = 'Kollipara Pavan Kumar (1AM24CI074)\nBhavana (1AM24CI31)\nTejashree (1AM25CI411)\nHemanth Srinivas (1AM25CI402)'

replacements = {
    'TITLE OF THE PROJECT': title,
    'Presented By : NAME (USN)': 'Presented By :\n' + team,
    'ABSTRACT': 'ABSTRACT\n\nAn AI-enabled camera system that monitors live video for safety risks. The project combines person detection, fall detection, fire and smoke detection, and dangerous-item detection to support faster awareness of incidents.',
    'INTRODUCTION': '1. INTRODUCTION\n\nTraditional CCTV systems mainly record events for later review. AI Safety Camera adds real-time analysis so the system can identify people and selected hazards as they appear in the camera feed.',
    'PROBLEM STATEMENT': '2. PROBLEM STATEMENT\n\nManual monitoring of camera feeds is difficult for long periods and can delay response to falls, fire, smoke, or dangerous items. The project addresses this gap with an automated, vision-based alerting pipeline.',
    'OBJECTIVES': '3. OBJECTIVES\n\n• Detect people in live or recorded video\n• Identify fall events using pose-based analysis\n• Detect fire and smoke\n• Detect dangerous items with a trained object-detection model\n• Provide a practical foundation for real-time safety monitoring',
    'LITERATURE REVIEW(Recent Papers i.e., Last 3 Years)': '4. LITERATURE REVIEW\n\nRecent computer-vision systems use YOLO-style detectors for fast object localization and pose estimation for human-activity analysis. These approaches support real-time monitoring while keeping deployment requirements manageable.',
    'HARDWARE AND SOFTWARE REQUIREMENTS': '5. HARDWARE AND SOFTWARE REQUIREMENTS\n\nHardware\n• Camera or video source\n• Computer with GPU support recommended\n\nSoftware\n• Python and OpenCV\n• Ultralytics YOLO models\n• Trained weights for safety-object detection\n• Dataset labels and evaluation scripts',
    '6. Methodology (System Architecture)': '6. METHODOLOGY\n\nCamera / video input → frame preprocessing → AI detection models → event classification → visual result / alert\n\nThe pipeline uses separate detection components for people, falls, fire and smoke, and dangerous items. Outputs can be combined for a single safety-monitoring view.',
    '7. Implementation': '7. IMPLEMENTATION\n\nThe project includes Python modules for camera testing, person detection, fall detection, and fire/smoke monitoring. YOLO model weights and dataset utilities support training, label inspection, validation, and review of predictions.',
    '8. Results': '8. RESULTS\n\nThe project produces annotated detection outputs and training artifacts, including prediction images, confusion matrices, precision-recall curves, F1 curves, and validation results. These outputs support model review and future tuning.',
    '9. Conclusion': '9. CONCLUSION\n\nAI Safety Camera provides a modular base for automated video safety monitoring. Combining object detection with pose-based fall analysis can reduce reliance on continuous manual observation. Future work can improve alert delivery, camera coverage, and evaluation across varied environments.',
    'REFERENCES': 'REFERENCES\n\n1. Ultralytics YOLO documentation and model framework\n2. OpenCV documentation\n3. Project datasets, labels, training runs, and evaluation outputs\n4. Python modules developed for the AI Safety Camera project',
    'TABLE OF CONTENTS': 'TABLE OF CONTENTS\n\n1. Abstract\n2. Introduction\n3. Problem Statement\n4. Objectives\n5. Literature Review\n6. Hardware and Software Requirements\n7. Methodology\n8. Implementation\n9. Results\n10. Conclusion\n11. References',
}

for slide in prs.slides:
    for shape in slide.shapes:
        if not hasattr(shape, 'text_frame'):
            continue
        current = shape.text.strip()
        for key, value in replacements.items():
            if key in current:
                shape.text = current.replace(key, value)
                break

prs.save(str(out))
print(out)
