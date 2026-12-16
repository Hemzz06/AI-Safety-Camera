import fs from 'node:fs/promises';
import path from 'node:path';
const { Presentation, PresentationFile } = await import('file:///C:/Users/Welcome/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs');

const OUT = path.resolve('Phishing_Website_Detection_Research.pptx');
const DRAFT = path.resolve('.presentation-draft');
await fs.mkdir(DRAFT, { recursive: true });

const W = 1280, H = 720;
const C = { navy:'#0B1F33', blue:'#1D4ED8', teal:'#0F766E', cyan:'#22D3EE', ink:'#102A43', gray:'#52606D', light:'#F5F7FA', pale:'#E8F1FB', red:'#C2410C', white:'#FFFFFF', gold:'#F59E0B' };
const FONT = 'Arial';

function box(slide, x,y,w,h, fill='none', radius=0) {
  const s=slide.shapes.add({geometry: radius ? 'roundRect':'rect', position:{left:x,top:y,width:w,height:h}, fill, line:{style:'solid',fill:'none',width:0}}); return s;
}
function text(slide, txt, x,y,w,h, style={}, name='') {
  const s=slide.shapes.add({name, geometry:'textbox', position:{left:x,top:y,width:w,height:h}, fill:'none', line:{style:'solid',fill:'none',width:0}});
  s.text=txt; s.text.style={fontFamily:FONT, fontSize:'18pt', color:C.ink, ...style}; return s;
}
function title(slide, t, sub='') { text(slide,t,64,42,1120,50,{fontSize:'28pt',bold:true,color:C.navy},'Title'); if(sub) text(slide,sub,66,96,1100,36,{fontSize:'14pt',color:C.gray},'Subtitle'); }
function footer(slide, n, source='') { text(slide,`${n}`,1180,680,40,20,{fontSize:'10pt',color:C.gray},'Page number'); if(source) text(slide,source,64,674,1000,24,{fontSize:'9pt',italic:true,color:C.gray},'Source'); }
function bullet(slide, items, x,y,w,h, size='17pt', color=C.ink) { text(slide, items.join('. ')+'.',x,y,w,h,{fontSize:size,color,breakLine:false}); }
function pill(slide, label,x,y,w,fill,color=C.white) { box(slide,x,y,w,34,fill,17); text(slide,label,x+10,y+6,w-20,22,{fontSize:'11pt',bold:true,color,align:'center'}); }

const p = Presentation.create({slideSize:{width:W,height:H}});

// 1 Cover
{ const s=p.slides.add(); s.background.fill=C.navy; box(s,760,0,520,720,C.blue); box(s,850,80,300,300,C.cyan,150); box(s,900,130,200,200,C.navy,100); box(s,935,165,130,130,C.white,65); text(s,'PHISHING\nWEBSITE\nDETECTION',72,150,650,180,{fontSize:'38pt',bold:true,color:C.white},'Title'); text(s,'A human-friendly review of 10 research papers',76,360,560,40,{fontSize:'19pt',color:'#D8E7F5'}); text(s,'Computer Science Research Presentation',76,520,500,26,{fontSize:'13pt',color:'#9CC4E4'}); text(s,'December 2026',76,555,300,24,{fontSize:'12pt',italic:true,color:'#9CC4E4'}); }

// 2 question
{ const s=p.slides.add(); s.background.fill=C.light; title(s,'Why phishing websites are still difficult to stop','A fake page can look familiar, arrive through a trusted channel, and disappear quickly'); box(s,66,170,500,360,C.white,18); text(s,'The basic trick',96,205,380,30,{fontSize:'20pt',bold:true,color:C.blue}); text(s,'Attackers copy the look and language of a real service, then ask the visitor to “sign in,” pay, or verify an account.',96,255,400,110,{fontSize:'22pt',color:C.navy}); pill(s,'Trust the page',96,410,150,C.red); pill(s,'Enter credentials',260,410,190,C.gold,C.navy); box(s,640,170,560,360,C.navy,18); text(s,'The research question',680,210,460,30,{fontSize:'20pt',bold:true,color:C.cyan}); text(s,'How can a system recognize a dangerous website before a person gives away sensitive information?',680,265,450,130,{fontSize:'25pt',bold:true,color:C.white}); text(s,'The 10 papers answer this from different angles: URL patterns, page structure, learning algorithms, and visual identity.',680,430,430,70,{fontSize:'15pt',color:'#D8E7F5'}); footer(s,2); }

// 3 workflow
{ const s=p.slides.add(); s.background.fill=C.white; title(s,'A phishing attack has several moments to catch','Detection can happen before, during, or after the page loads'); const steps=[['1','Link arrives','Email, message, ad, or social post'],['2','User opens it','The address may look almost right'],['3','Page builds trust','Branding, logos, urgency, familiar forms'],['4','Data is requested','Password, card, OTP, or personal details'],['5','Information is stolen','The page redirects or quietly sends data']]; steps.forEach((a,i)=>{let x=70+i*240; box(s,x,220,190,190,i===4?'#FFF1F2':C.pale,18); text(s,a[0],x+18,240,42,45,{fontSize:'26pt',bold:true,color:i===4?C.red:C.blue}); text(s,a[1],x+18,300,150,30,{fontSize:'16pt',bold:true,color:C.navy}); text(s,a[2],x+18,342,150,52,{fontSize:'12pt',color:C.gray}); if(i<4) text(s,'→',x+194,290,40,30,{fontSize:'22pt',bold:true,color:C.teal});}); text(s,'The earlier the warning, the less opportunity the attacker has to manipulate the user.',72,510,980,35,{fontSize:'19pt',bold:true,color:C.teal}); footer(s,3); }

// 4 evolution
{ const s=p.slides.add(); s.background.fill=C.light; title(s,'Detection evolved from simple lists to layered evidence','Each generation adds context, but also adds complexity'); const items=[['2010–2011','URL and feature clues','PhishDef, CANTINA+'],['2014–2020','Streaming, raw HTML, and hybrid features','PhishStorm, Look Before You Leap'],['2022','URL + HTML + machine learning','Aljofey et al.; hybrid-feature studies'],['2023–2024','Surveys, visual analysis, and deep learning','Systematic reviews and state-of-the-art work']]; items.forEach((a,i)=>{let y=170+i*105; box(s,88,y,1100,78,C.white,16); box(s,88,y,20,78,[C.blue,C.teal,C.gold,C.red][i]); text(s,a[0],125,y+15,140,25,{fontSize:'13pt',bold:true,color:C.gray}); text(s,a[1],290,y+12,370,28,{fontSize:'18pt',bold:true,color:C.navy}); text(s,a[2],690,y+15,450,25,{fontSize:'14pt',color:C.gray});}); footer(s,4); }

// 5 url
{ const s=p.slides.add(); s.background.fill=C.white; title(s,'URL features are fast, cheap, and useful—but not enough','The address is often the first signal a detector can inspect'); box(s,70,175,470,370,C.navy,18); text(s,'What a URL model notices',100,210,380,30,{fontSize:'20pt',bold:true,color:C.cyan}); bullet(s,['Unusual length or symbols','Misspelled brand names','Too many subdomains','Suspicious redirects','New or low-reputation domains'],100,270,360,180,'18pt',C.white); box(s,610,175,570,370,C.pale,18); text(s,'Strengths',650,215,220,25,{fontSize:'18pt',bold:true,color:C.teal}); bullet(s,['Very quick to run','Works before page rendering','Easy to scale across large link streams'],650,260,450,110,'17pt'); text(s,'Limit',650,405,220,25,{fontSize:'18pt',bold:true,color:C.red}); text(s,'Attackers can use clean-looking URLs, compromised domains, URL shorteners, or newly generated pages.',650,445,450,62,{fontSize:'17pt',color:C.ink}); footer(s,5,'Papers 1, 3, and 4'); }

// 6 html
{ const s=p.slides.add(); s.background.fill=C.light; title(s,'HTML and page structure reveal the imitation','The page itself often tells a richer story than its address'); const left=['Login forms and password fields','External links and redirects','Hidden elements and scripts','Text, titles, and metadata','Similarity to known phishing pages']; bullet(s,left,80,190,500,250,'19pt'); box(s,700,170,430,350,C.white,18); text(s,'A detector can combine clues',740,205,350,30,{fontSize:'19pt',bold:true,color:C.blue}); const clues=[['URL','domain, length, tokens'],['HTML','forms, links, scripts'],['Visual','logos, layout, screenshots'],['Behavior','redirects, credential-taking']]; clues.forEach((a,i)=>{let y=270+i*58; pill(s,a[0],740,y,100,[C.blue,C.teal,C.gold,C.red][i]); text(s,a[1],860,y+7,220,22,{fontSize:'13pt',color:C.gray});}); footer(s,6,'Papers 2, 5, 6, and 7'); }

// 7 machine learning
{ const s=p.slides.add(); s.background.fill=C.white; title(s,'Machine learning turns many weak clues into one decision','The best models learn combinations that are hard to spot by hand'); const cols=[['Input','URL, HTML, text, links, DNS'],['Model','Random Forest, XGBoost, SVM, neural networks'],['Output','Phishing probability or class'],['Trade-off','Accuracy, speed, false alarms, drift']]; cols.forEach((a,i)=>{let x=72+i*290; box(s,x,200,240,220,i===3?'#FFF7ED':C.pale,18); text(s,a[0],x+20,225,190,26,{fontSize:'17pt',bold:true,color:i===3?C.red:C.blue}); text(s,a[1],x+20,280,190,90,{fontSize:'17pt',color:C.navy}); if(i<3) text(s,'→',x+246,285,35,30,{fontSize:'22pt',bold:true,color:C.teal});}); text(s,'Important caution',72,500,200,26,{fontSize:'17pt',bold:true,color:C.red}); text(s,'Accuracy numbers are only comparable when datasets, class balance, features, and evaluation methods are similar.',280,498,800,35,{fontSize:'18pt',color:C.ink}); footer(s,7); }

// 8 visual
{ const s=p.slides.add(); s.background.fill=C.navy; title(s,'Visual detection asks: “Which real brand is being copied?”','A screenshot can expose deception even when the URL looks ordinary'); text(s,'Logo + layout + interaction',78,175,500,34,{fontSize:'26pt',bold:true,color:C.white}); text(s,'Recent systems compare the page’s visual identity with legitimate brand references, then look for evidence that the page is trying to collect credentials.',80,235,510,120,{fontSize:'20pt',color:'#D8E7F5'}); box(s,720,150,360,330,C.white,18); box(s,750,190,300,55,C.pale,10); text(s,'Brand login',790,207,210,24,{fontSize:'17pt',bold:true,color:C.navy,align:'center'}); box(s,770,285,260,42,'#E5E7EB',7); box(s,770,355,260,42,'#E5E7EB',7); box(s,830,420,140,34,C.blue,17); text(s,'A visual clone can look convincing',680,530,500,30,{fontSize:'16pt',italic:true,color:'#B8DDF4',align:'center'}); footer(s,8,'Related research: visual and deep-learning detection'); }

// 9 paper map 1
{ const s=p.slides.add(); s.background.fill=C.light; title(s,'The first five papers build the foundation','They move from URL clues toward richer page-level evidence'); const paras=[
'1. PhishDef shows that the words and structure of a URL can provide a fast first warning. URL analysis is lightweight and can screen large numbers of links before a webpage is fully opened.',
'2. CANTINA+ combines HTML, search-engine, and third-party signals instead of trusting one clue. Its contribution is showing how several small indicators can work together to identify a phishing page more reliably.',
'3. PhishStorm focuses on streaming analytics so suspicious links can be identified quickly. This is useful for email, messaging, and social-media systems where links appear continuously.',
'4. Look Before You Leap tests raw URL and HTML characteristics, reducing reliance on hand-crafted rules. The paper explores whether models can learn directly from information already present in a link and webpage.',
'5. The hybrid-feature study shows why combining URL, hyperlink, and webpage evidence can improve detection. A broader description of the site gives the classifier more context than any single feature.'
]; paras.forEach((r,i)=>text(s,r,80,150+i*82,1080,52,{fontSize:'15pt',color:C.ink})); footer(s,9); }

// 10 paper map 2
{ const s=p.slides.add(); s.background.fill=C.white; title(s,'The next five papers broaden the field','Recent work emphasizes datasets, surveys, and future directions'); const paras=[
'6. The URL-and-HTML study tests several machine-learning and deep-learning classifiers for target-independent detection. Using both the address and page source may help recognize attacks against brands that were not seen during training.',
'7. The multipurpose-dataset paper evaluates web-technology features and supports more repeatable comparisons. Consistent examples of legitimate and phishing websites are essential when researchers compare algorithms.',
'8. The systematic review compares list-based, visual, heuristic, machine-learning, and deep-learning methods. It shows how the field has moved from simple rules toward systems that combine several types of evidence.',
'9. The survey “Phishing or Not Phishing?” organizes the field into list, similarity, and machine-learning approaches. It also highlights changing attacks, false alarms, limited datasets, and the need for updated evaluation.',
'10. The state-of-the-art review discusses artificial intelligence, deep learning, and the open problems researchers still face. Future systems need to be faster, more explainable, resistant to evasion, and able to detect unseen campaigns.'
]; paras.forEach((r,i)=>text(s,r,80,150+i*82,1080,52,{fontSize:'15pt',color:C.ink})); footer(s,10); }

// 11 findings
{ const s=p.slides.add(); s.background.fill=C.light; title(s,'What the literature says overall','No single signal is reliable enough on its own'); const findings=[['1','Layered detection is stronger','URL checks are fast; HTML and visual checks add context.'],['2','False positives matter','A detector that blocks legitimate sites quickly loses trust.'],['3','Datasets shape results','Reported accuracy depends on how data was collected and labeled.'],['4','Attackers adapt','Models need monitoring, fresh data, and protection against evasion.']]; findings.forEach((a,i)=>{let x=75+(i%2)*570, y=175+Math.floor(i/2)*190; box(s,x,y,500,145,C.white,18); text(s,a[0],x+22,y+20,42,42,{fontSize:'26pt',bold:true,color:[C.blue,C.teal,C.gold,C.red][i]}); text(s,a[1],x+90,y+22,360,25,{fontSize:'18pt',bold:true,color:C.navy}); text(s,a[2],x+90,y+65,360,55,{fontSize:'15pt',color:C.gray});}); footer(s,11); }

// 12 conclusion
{ const s=p.slides.add(); s.background.fill=C.navy; title(s,'A practical takeaway for a real detector','Use different kinds of evidence at different speeds'); const layers=[['Immediate','URL and reputation checks',C.cyan],['Fast','HTML, forms, links, and scripts',C.teal],['Deep','Visual similarity and behavior',C.gold],['Learning loop','Feedback, new samples, and drift monitoring',C.red]]; layers.forEach((a,i)=>{let y=165+i*90; box(s,100+i*45,y,900-i*90,60,a[2],10); text(s,a[0],125+i*45,y+14,160,25,{fontSize:'16pt',bold:true,color:C.navy}); text(s,a[1],310+i*45,y+14,520,25,{fontSize:'17pt',bold:true,color:C.white});}); text(s,'The goal is not a perfect prediction. It is a timely, explainable warning before trust becomes a loss.',100,570,1000,42,{fontSize:'21pt',bold:true,color:C.white}); footer(s,12); }

// 13 references 1
{ const s=p.slides.add(); s.background.fill=C.white; title(s,'References 1 of 2','Links are included so the sources can be checked directly'); const refs=[
'1. Xiang et al. (2010). PhishDef: URL Names Say It All. https://arxiv.org/abs/1009.2275',
'2. Xiang et al. (2011). CANTINA+: A Feature-Rich Machine Learning Framework for Detecting Phishing Web Sites. https://doi.org/10.1145/2019599.2019606',
'3. Abdelhamid et al. (2014). PhishStorm: Detecting Phishing With Streaming Analytics. https://orbilu.uni.lu/handle/10993/20053',
'4. Le et al. (2020). Look Before You Leap: Detecting Phishing Web Pages by Exploiting Raw URL and HTML Characteristics. https://arxiv.org/abs/2011.04412',
'5. Safi & Singh (2022). Modeling Hybrid Feature-Based Phishing Websites Detection Using Machine Learning Techniques. https://pmc.ncbi.nlm.nih.gov/articles/PMC8935623/'
]; refs.forEach((r,i)=>text(s,r,70,150+i*82,1140,58,{fontSize:'13pt',color:C.ink})); footer(s,13); }

// 14 references 2
{ const s=p.slides.add(); s.background.fill=C.light; title(s,'References 2 of 2','The final three sources help frame the field and its open questions'); const refs=[
'6. Aljofey et al. (2022). An Effective Detection Approach for Phishing Websites Using URL and HTML Features. https://doi.org/10.1038/s41598-022-10841-5',
'7. Al-Sarem et al. (2022). Phishing Websites Detection Using a Novel Multipurpose Dataset and Web Technologies Features. https://www.sciencedirect.com/science/article/pii/S0957417422012301',
'8. Safi & Singh (2023). A Systematic Literature Review on Phishing Website Detection Techniques. https://doi.org/10.1016/j.jksuci.2023.01.004',
'9. Asiri et al. (2023). Phishing or Not Phishing? A Survey on the Detection of Phishing Websites. https://doi.org/10.1109/ACCESS.2023.3247135',
'10. Leng et al. (2024). A State-of-the-Art Review on Phishing Website Detection Techniques. https://doi.org/10.1109/ACCESS.2024.3514972'
]; refs.forEach((r,i)=>text(s,r,70,150+i*82,1140,58,{fontSize:'13pt',color:C.ink})); text(s,'Thank you',70,610,300,38,{fontSize:'22pt',bold:true,color:C.blue}); footer(s,14); }

for (const [i, slide] of p.slides.items.entries()) { const png=await p.export({slide,format:'png',scale:1}); await fs.writeFile(path.join(DRAFT,`slide-${String(i+1).padStart(2,'0')}.png`),new Uint8Array(await png.arrayBuffer())); }
const pptx=await PresentationFile.exportPptx(p); await pptx.save(OUT); console.log(OUT);
