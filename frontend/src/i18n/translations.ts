import type { Language } from '../types/medilo';

export interface UiStrings {
  statusNormal: string;
  statusAttention: string;
  statusUrgent: string;
  normalRange: string;
  verified: string;
  checkPdf: string;
  evidence: string;
  pdfQuote: string;
  pageLabel: string;
  unverifiedNote: string;
  tipLabel: string;
  disclaimerTitle: string;
  disclaimerBody: string;
  shareCard: string;
  deleteReport: string;
  confirmDelete: string;
  cancel: string;
  newReport: string;
  summaryTitle: string;
  audioReady: string;
  listenSummary: string;
  pauseVoice: string;
  clinicalFocus: string;
  biomarkersTitle: string;
  biomarkersSubtitle: string;
  filterAll: string;
  askTitle: string;
  replayVoice: string;
  askButton: string;
  thinking: string;
  groundedReport: string;
  groundedPageIndex: string;
  generalKnowledge: string;
  scanningTitle: string;
  keyBiomarkers: string;
  close: string;
  printSavePdf: string;
  heroTitle: string;
  heroSubtitle: string;
  languageLabel: string;
  dropTitle: string;
  dropSubtitle: string;
  selectFile: string;
  changePdf: string;
  analyzeReport: string;
  uploadingReport: string;
  trySample: string;
  loadingSample: string;
  dragOrbit: string;
  translating: string;
  invalidPdfError: string;
  fileTooLargeError: string;
  readyToScanPrefix: string;
  readyToScanSuffix: string;
  hearMedilo: string;
  modeGreeting: string;
  modeScanning: string;
  modeSpeaking: string;
  modeAlert: string;
  capPageCitedTitle: string;
  capPageCitedDesc: string;
  capVoicesTitle: string;
  capVoicesDesc: string;
  capRagTitle: string;
  capRagDesc: string;
  trustHeading: string;
  trustSubheading: string;
  verifyHeading: string;
  verifyStep1Title: string;
  verifyStep1Desc: string;
  verifyStep2Title: string;
  verifyStep2Desc: string;
  verifyStep3Title: string;
  verifyStep3Desc: string;
  samplePreviewTitle: string;
  samplePreviewBadge: string;
  yourReading: string;
  shouldBeRange: string;
  stepUploading: string;
  stepExtracting: string;
  stepIndexing: string;
  stepAnalyzing: string;
  stepSynthesizing: string;
}

const EN_STRINGS: UiStrings = {
  statusNormal: 'Normal',
  statusAttention: 'Attention',
  statusUrgent: 'Urgent',
  normalRange: 'Normal range:',
  verified: 'Verified',
  checkPdf: 'Check PDF',
  evidence: 'Evidence',
  pdfQuote: 'PDF Quote',
  pageLabel: 'Page',
  unverifiedNote:
    'This value could not be auto-matched in extracted PDF text. Please confirm directly on your original report.',
  tipLabel: 'Tip:',
  disclaimerTitle: 'Educational & Clarity Aid Only:',
  disclaimerBody:
    'Medilo translates lab values into plain language and is not a substitute for professional medical advice, diagnosis, or treatment. Always consult your physician.',
  shareCard: 'Share Card',
  deleteReport: 'Delete Report',
  confirmDelete: 'Confirm Delete',
  cancel: 'Cancel',
  newReport: 'New Report',
  summaryTitle: 'Plain-Language Summary',
  audioReady: 'Audio Ready',
  listenSummary: 'Listen to Summary',
  pauseVoice: 'Pause Voice',
  clinicalFocus: 'Clinical Focus',
  biomarkersTitle: 'Clinical Biomarkers',
  biomarkersSubtitle: 'Hover for 3D depth · Click any card to hear a voice explanation',
  filterAll: 'All',
  askTitle: 'Ask About Your Report',
  replayVoice: 'Replay voice answer',
  askButton: 'Ask',
  thinking: 'Thinking...',
  groundedReport: 'Grounded in Your Report',
  groundedPageIndex: 'Grounded via PageIndex Tree',
  generalKnowledge: 'General Medical Knowledge (Not from PDF)',
  scanningTitle: 'Scanning your clinical report',
  keyBiomarkers: 'Key Biomarkers',
  close: 'Close',
  printSavePdf: 'Print / Save PDF',
  heroTitle: 'Understand every lab report in plain, spoken clarity.',
  heroSubtitle:
    'Drop any diagnostic PDF. Medilo verifies every biomarker against clinical ranges, quotes the exact report page, and narrates your summary in English or Hindi.',
  languageLabel: 'Language',
  dropTitle: 'Drop your medical report or X-ray / MRI scan',
  dropSubtitle: 'Or click to browse · PDF, PNG, JPG, DICOM (.dcm) up to 16 MB',
  selectFile: 'Select File',
  changePdf: 'Change File',
  analyzeReport: 'Analyze Report',
  uploadingReport: 'Uploading...',
  trySample: 'Try Sample Report',
  loadingSample: 'Loading Sample...',
  dragOrbit: 'Drag Avatar to Orbit',
  translating: 'Translating...',
  invalidPdfError: 'Please select a PDF, image (.png, .jpg, .webp), or DICOM (.dcm) file.',
  fileTooLargeError: 'This PDF exceeds the 16 MB upload limit.',
  readyToScanPrefix: 'Ready to scan',
  readyToScanSuffix: 'Click Analyze Report whenever you are ready.',
  hearMedilo: 'Hear Medilo',
  modeGreeting: 'Greeting',
  modeScanning: 'Scanning',
  modeSpeaking: 'Speaking',
  modeAlert: 'Alert',
  capPageCitedTitle: 'Page-Cited',
  capPageCitedDesc: 'Biomarker Range & PDF Line Matching',
  capVoicesTitle: '2 Voices',
  capVoicesDesc: 'Native Murf GEN3 Accents (en-IN / hi-IN)',
  capRagTitle: '3-Layer',
  capRagDesc: 'Hybrid Chunked + PageIndex + Local RAG',
  trustHeading: 'Built for clinical clarity and verifiable trust',
  trustSubheading:
    'Every biomarker signal is cross-checked against medical reference thresholds and linked back to the exact PDF page and line.',
  verifyHeading: 'How Medilo verifies your report',
  verifyStep1Title: 'Layout-Aware PDF & OCR Extraction',
  verifyStep1Desc:
    'Reads multi-column diagnostic tables with page markers and automatic Vision OCR fallback for scanned PDFs.',
  verifyStep2Title: 'Deterministic Range Guardrails',
  verifyStep2Desc:
    'Cross-checks extracted numbers against canonical biomarker ranges so abnormal values are never mislabeled normal.',
  verifyStep3Title: 'Page-Cited Q&A + Murf Voice',
  verifyStep3Desc:
    'Ask follow-up questions by text or voice and inspect the exact PDF excerpt behind every answer.',
  samplePreviewTitle: 'Sample Biomarker & Evidence Preview',
  samplePreviewBadge: 'Sample · p.1',
  yourReading: 'Your reading',
  shouldBeRange: 'Should be',
  stepUploading: 'Securing & uploading your report PDF',
  stepExtracting: 'Reading lab values & tables from PDF',
  stepIndexing: 'Cross-checking clinical reference ranges',
  stepAnalyzing: 'Writing plain-language explanation',
  stepSynthesizing: 'Preparing Indian voice narration',
};

const HI_STRINGS: UiStrings = {
  statusNormal: 'सामान्य',
  statusAttention: 'ध्यान दें',
  statusUrgent: 'तुरंत ध्यान',
  normalRange: 'सामान्य सीमा:',
  verified: 'सत्यापित',
  checkPdf: 'PDF जांचें',
  evidence: 'प्रमाण',
  pdfQuote: 'PDF अंश',
  pageLabel: 'पेज',
  unverifiedNote:
    'यह मान निकाले गए PDF टेक्स्ट में स्वतः नहीं मिला। कृपया अपनी मूल रिपोर्ट में पुष्टि करें।',
  tipLabel: 'सुझाव:',
  disclaimerTitle: 'केवल जानकारी और स्पष्टता के लिए:',
  disclaimerBody:
    'मेडिलो आपकी रिपोर्ट को सरल भाषा में समझाता है, यह डॉक्टर की सलाह या इलाज का विकल्प नहीं है। कृपया अपने चिकित्सक से परामर्श अवश्य लें।',
  shareCard: 'कार्ड साझा करें',
  deleteReport: 'रिपोर्ट हटाएं',
  confirmDelete: 'हटाने की पुष्टि करें',
  cancel: 'रद्द करें',
  newReport: 'नई रिपोर्ट',
  summaryTitle: 'सरल भाषा सारांश',
  audioReady: 'आवाज़ तैयार है',
  listenSummary: 'सारांश सुनें',
  pauseVoice: 'रोकें',
  clinicalFocus: 'मुख्य ध्यान बिंदु',
  biomarkersTitle: 'प्रमुख जांच मापदंड (Biomarkers)',
  biomarkersSubtitle: 'आवाज़ में सरल व्याख्या सुनने के लिए किसी भी कार्ड पर क्लिक करें',
  filterAll: 'सभी',
  askTitle: 'अपनी रिपोर्ट के बारे में पूछें',
  replayVoice: 'जवाब फिर से सुनें',
  askButton: 'पूछें',
  thinking: 'सोच रहे हैं...',
  groundedReport: 'आपकी रिपोर्ट पर आधारित',
  groundedPageIndex: 'PageIndex ट्री द्वारा सत्यापित',
  generalKnowledge: 'सामान्य चिकित्सकीय जानकारी (PDF से नहीं)',
  scanningTitle: 'आपकी रिपोर्ट की जांच हो रही है',
  keyBiomarkers: 'प्रमुख मापदंड',
  close: 'बंद करें',
  printSavePdf: 'प्रिंट / PDF सेव करें',
  heroTitle: 'अपनी हर लैब रिपोर्ट को सरल भाषा और आवाज़ में समझें।',
  heroSubtitle:
    'कोई भी लैब PDF डालें। मेडिलो हर मान को मेडिकल सीमाओं से जांचता है, रिपोर्ट के सटीक पेज का प्रमाण दिखाता है और हिन्दी या अंग्रेज़ी में समझाता है।',
  languageLabel: 'भाषा',
  dropTitle: 'अपनी मेडिकल रिपोर्ट या X-ray / MRI स्कैन यहाँ डालें',
  dropSubtitle: 'या चुनने के लिए क्लिक करें · PDF, PNG, JPG, DICOM (16 MB तक)',
  selectFile: 'फाइल चुनें',
  changePdf: 'फाइल बदलें',
  analyzeReport: 'रिपोर्ट जांचें',
  uploadingReport: 'अपलोड हो रहा है...',
  trySample: 'सैंपल रिपोर्ट देखें',
  loadingSample: 'लोड हो रहा है...',
  dragOrbit: '3D अवतार घुमाएं',
  translating: 'अनुवाद हो रहा है...',
  invalidPdfError: 'कृपया PDF, फोटो (.png, .jpg, .webp), या DICOM (.dcm) फाइल चुनें।',
  fileTooLargeError: 'यह PDF 16 MB की सीमा से अधिक है।',
  readyToScanPrefix: 'जांच के लिए तैयार:',
  readyToScanSuffix: 'जब आप तैयार हों तो "रिपोर्ट जांचें" पर क्लिक करें।',
  hearMedilo: 'मेडिलो की आवाज़ सुनें',
  modeGreeting: 'स्वागत',
  modeScanning: 'स्कैनिंग',
  modeSpeaking: 'बोल रहा है',
  modeAlert: 'चेतावनी',
  capPageCitedTitle: 'पेज-प्रमाणित',
  capPageCitedDesc: 'बायोमार्कर सीमा और PDF पंक्ति मिलान',
  capVoicesTitle: '2 आवाज़ें',
  capVoicesDesc: 'Murf GEN3 भारतीय आवाज़ (en-IN / hi-IN)',
  capRagTitle: '3-स्तरीय',
  capRagDesc: 'हाइब्रिड चंक्ड + PageIndex + लोकल RAG',
  trustHeading: 'सटीक स्पष्टता और प्रमाणित भरोसे के लिए निर्मित',
  trustSubheading:
    'हर बायोमार्कर संकेत को मेडिकल मानक सीमाओं से जांचा जाता है और रिपोर्ट के सटीक पेज व पंक्ति से जोड़ा जाता है।',
  verifyHeading: 'मेडिलो आपकी रिपोर्ट की जांच कैसे करता है',
  verifyStep1Title: 'लेआउट-अवेयर PDF और OCR एक्सट्रैक्शन',
  verifyStep1Desc:
    'मल्टी-कॉलम लैब टेबल को पेज नंबर के साथ पढ़ता है और स्कैन किए गए PDF के लिए ऑटोमैटिक Vision OCR उपयोग करता है।',
  verifyStep2Title: 'मानक सीमा सत्यापन (Guardrails)',
  verifyStep2Desc:
    'निकाले गए मानों को मानक मेडिकल सीमाओं से जांचता है ताकि असामान्य मान कभी सामान्य न दिखें।',
  verifyStep3Title: 'पेज-प्रमाणित प्रश्नोत्तर + Murf आवाज़',
  verifyStep3Desc:
    'टेक्स्ट या आवाज़ में सवाल पूछें और हर जवाब के पीछे मूल PDF का सटीक अंश देखें।',
  samplePreviewTitle: 'सैंपल बायोमार्कर और प्रमाण झलक',
  samplePreviewBadge: 'सैंपल · पेज 1',
  yourReading: 'आपका मान',
  shouldBeRange: 'सामान्य होना चाहिए',
  stepUploading: 'आपकी रिपोर्ट PDF सुरक्षित रूप से अपलोड हो रही है',
  stepExtracting: 'PDF से जांच के मान और टेबल पढ़े जा रहे हैं',
  stepIndexing: 'मेडिकल मानक सीमाओं से मिलान हो रहा है',
  stepAnalyzing: 'सरल भाषा में स्पष्ट व्याख्या तैयार हो रही है',
  stepSynthesizing: 'भारतीय आवाज़ में सारांश तैयार हो रहा है',
};

export function getUiStrings(language: Language): UiStrings {
  return language === 'hi' ? HI_STRINGS : EN_STRINGS;
}
