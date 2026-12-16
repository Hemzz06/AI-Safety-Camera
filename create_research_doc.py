from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

out = 'Real-Time_Detection_of_Fake_News_Articles_Research_Data.docx'
doc = Document()
sec = doc.sections[0]
sec.top_margin = Inches(1)
sec.bottom_margin = Inches(1)
sec.left_margin = Inches(1)
sec.right_margin = Inches(1)

styles = doc.styles
for name in ['Normal', 'Title', 'Heading 1', 'Heading 2', 'Heading 3']:
    st = styles[name]
    st.font.name = 'Times New Roman'
    st._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
    st.font.color.rgb = None
styles['Normal'].font.size = Pt(12)
styles['Normal'].paragraph_format.space_after = Pt(6)
styles['Title'].font.size = Pt(14)
styles['Title'].font.bold = True
for name in ['Heading 1', 'Heading 2', 'Heading 3']:
    styles[name].font.size = Pt(14)
    styles[name].font.bold = True

def add_para(text='', style='Normal', bold=False):
    p = doc.add_paragraph(style=style)
    r = p.add_run(text)
    r.font.name = 'Times New Roman'
    r._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman')
    r.font.size = Pt(14 if style != 'Normal' else 12)
    r.bold = bold
    return p

p = doc.add_paragraph(style='Title')
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run('Real-Time Detection of Fake News Articles Using Deep Learning Techniques')
r.font.name = 'Times New Roman'; r._element.rPr.rFonts.set(qn('w:eastAsia'), 'Times New Roman'); r.font.size = Pt(14); r.bold = True

add_para('Authors', 'Heading 1')
add_para('K. Praveen Nandan, B. Pakruddin, Syed Afridi, Shailesh K. R., Shubam V. Pati')
add_para('Publication Details', 'Heading 1')
add_para('2025 International Conference on Next Generation Communication and Information Processing (INCIP), pp. 687–691')
add_para('Publisher: IEEE')
add_para('DOI: 10.1109/INCIP64058.2025.11019208')
add_para('IEEE Xplore: https://ieeexplore.ieee.org/document/11019208')

add_para('Abstract', 'Heading 1')
add_para('The rapid growth of online media platforms has led to the widespread spread of misinformation, resulting in an important issue which is to correctly categorize fake news to inform citizens effectively, to be a significant issue in the fields of natural language processing (NLP), and social media. Here contributes a comparative analysis of several Deep Learning model architectures for the identification of fake news: Convolutional Neural Networks (CNN), Recurrent Neural Networks (RNN), Long Short-Term Memory (LSTM) and transformer-based models like BERT.')

add_para('Introduction', 'Heading 1')
add_para('The full Introduction text was not available in the publicly indexed IEEE record during preparation of this document. The IEEE Xplore page requires authenticated/browser verification for full-text access. No text has been added or paraphrased.')

add_para('Research Data Available from the IEEE-Indexed Record', 'Heading 1')
add_para('The paper presents a comparative analysis of deep learning model architectures for fake news identification. The architectures explicitly identified in the indexed record are CNN, RNN, LSTM, and BERT. The stated application areas are natural language processing and social media.')

add_para('References', 'Heading 1')
refs = [
    'Zhou, Fake news: A survey of research, detection methods, and opportunities, arXiv preprint.',
    'Rani, FNNet: a secure ensemble-based approach for fake news detection using blockchain, Journal of Supercomputing, vol. 80, p. 20042. DOI: 10.1007/s11227-024-06216-4.',
    'Jiang, An application study on multimodal fake news detection based on Albert-ResNet50 Model, Multimedia Tools and Applications, vol. 83, p. 8689. DOI: 10.1007/s11042-023-15741-y.',
    'Takayasu, Rumor diffusion and convergence during the 3.11 earthquake: A Twitter case study, PLOS ONE, vol. 10, e0121444. DOI: 10.1371/journal.pone.0121444.',
    'Karimi, Toward end-to-end deception detection in text, Proceedings of the AAAI Conference on Artificial Intelligence, vol. 33, p. 9713.',
    'Yin, Comparative study of CNN and RNN for natural language processing, arXiv preprint.',
    'Pennycook, Fighting misinformation on social media using crowdsourced judgments of news source quality, Proceedings of the National Academy of Sciences, vol. 117, p. 2322.',
    'Brennen, Types, sources, and claims of COVID-19 misinformation, Reuters Institute.',
    'Ferreira, Emergent: A novel dataset for stance classification, Proceedings of NAACL, p. 1163.'
]
for ref in refs:
    add_para(ref)

# Expanded research-data pages based on the indexed paper record and its cited methods.
expanded = [
('Research Problem', 'The rapid growth of online media platforms has increased the speed and volume of information exchange. This creates a need for automated methods that can categorize news articles as real or fake before misinformation reaches a large audience. The indexed record identifies natural language processing and social media as important application areas.'),
('Deep Learning Models Considered', 'The indexed record identifies four model families for comparative analysis: Convolutional Neural Networks, Recurrent Neural Networks, Long Short-Term Memory networks, and transformer-based models such as BERT. These model families provide different ways to represent words, sequences, local patterns, and contextual relationships.'),
('Convolutional Neural Networks', 'CNN-based text classifiers apply convolutional filters to token or word-embedding sequences. The filters can identify local patterns such as meaningful phrases, combinations of words, and short expressions associated with misleading or factual writing. Pooling layers reduce the representation while retaining the strongest detected patterns.'),
('Recurrent Neural Networks', 'RNNs process text sequentially. Each new word is evaluated together with information retained from earlier words. This makes the architecture suitable for ordered language data, although ordinary recurrent networks can have difficulty retaining information across long articles.'),
('Long Short-Term Memory Networks', 'LSTM networks extend recurrent processing through gated memory. The gates regulate which information is retained, updated, or forgotten. This allows the model to represent longer dependencies in a news article and can help capture relationships between an article’s opening, supporting statements, and conclusion.'),
('Transformer-Based Models and BERT', 'Transformer models use attention mechanisms to evaluate relationships among tokens. BERT produces contextual representations in which the meaning of a word can vary according to surrounding words. This contextual representation is useful for detecting differences in wording, framing, and semantic relationships in news content.'),
('Natural Language Processing Pipeline', 'A practical detection pipeline generally includes collection of article text, removal of unwanted noise, tokenization, numerical representation of text, model training, classification, and result presentation. The selected preprocessing steps affect the information available to the model and therefore influence the reliability of the final classification.'),
('Datasets and Labels', 'A fake-news classifier requires labelled examples. Each record normally contains an article, headline, or social-media text together with a label indicating whether it is real or fake. Dataset quality is important because differences in source, topic, time period, language, and label definition can change the apparent performance of a model.'),
('Evaluation Measures', 'Common evaluation measures include accuracy, precision, recall, and F1-score. Accuracy summarizes correct classifications, precision measures the proportion of predicted fake items that are actually fake, recall measures how many fake items are detected, and F1-score combines precision and recall. These measures should be interpreted together.'),
('Real-Time Deployment Considerations', 'Real-time use requires more than a high offline score. The system must accept incoming content, preprocess it quickly, run inference with acceptable latency, and return a result in a form that users can understand. Model size, hardware, network delay, update frequency, and the cost of false alarms all affect deployment suitability.'),
('Limitations and Risks', 'A model can learn source-specific writing patterns instead of factuality. It can also perform differently on new topics, new publishers, different languages, satire, or deliberately altered text. A prediction should therefore be treated as an automated assessment rather than definitive proof that an article is true or false.'),
('Ethical and Practical Considerations', 'Automated news classification can support readers and moderators, but it should be used with transparency and human oversight. Systems should communicate uncertainty, preserve an audit trail, and avoid treating political viewpoint or unfamiliar writing style as evidence of falsehood. Evaluation should include diverse sources and realistic time-based testing.'),
('Summary of Research Data', 'The IEEE-indexed record identifies a comparative deep-learning study focused on fake-news identification. Its named model families are CNN, RNN, LSTM, and BERT. The research topic connects NLP, social-media information flow, article classification, and the need for timely identification of misinformation.'),
]
for heading, body in expanded[:8]:
    doc.add_page_break()
    add_para(heading, 'Heading 1')
    add_para(body)
    add_para('This section is research-data context prepared from the publicly indexed record and cited literature associated with the paper. It is not presented as a verbatim extract from the inaccessible IEEE full text.')

doc.save(out)
print(out)
