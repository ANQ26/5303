export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  timestamp: string;
  emotionContext?: EmotionContext;
  learningState?: string;
}

export interface EmotionContext {
  focusScore?: number;
  confusionScore?: number;
  engagementScore?: number;
}

export interface FacialAnalysisResult {
  face_detected: boolean;
  primary_emotion?: string;
  emotion_scores?: Record<string, number>;
  focus_score: number;
  confusion_score: number;
  engagement_score: number;
  head_pose?: {
    yaw: number;
    pitch: number;
    roll: number;
  };
  eye_openness?: number;
  timestamp: string;
}

export interface VoiceAnalysisResult {
  voice_detected: boolean;
  primary_emotion?: string;
  emotion_scores?: Record<string, number>;
  pitch_mean?: number;
  pitch_std?: number;
  speech_rate?: number;
  intensity_mean?: number;
  confidence: number;
  audio_duration: number;
  timestamp: string;
}

export interface MultiModalState {
  timestamp: string;
  facial?: FacialAnalysisResult;
  voice?: VoiceAnalysisResult;
  overall_focus: number;
  overall_confusion: number;
  overall_engagement: number;
  learning_state: string;
  dominant_emotion: string;
}

export interface AdaptiveResponse {
  message: string;
  tone: 'encouraging' | 'patient' | 'challenging' | 'neutral';
  content_density: 'sparse' | 'normal' | 'dense';
  ui_color_suggestion: 'calming' | 'energizing' | 'focused' | 'default';
  learning_state: string;
  confidence: number;
  related_context?: string[];
  follow_up_suggestions: string[];
}

export interface EmotionHistoryPoint {
  timestamp: string;
  focus: number;
  confusion: number;
  engagement: number;
}

export interface AppState {
  sessionId: string | null;
  clientId: string;
  messages: ChatMessage[];
  isTyping: boolean;
  currentTheme: 'default' | 'calming' | 'energizing' | 'focused';
  contentDensity: 'sparse' | 'normal' | 'dense';
  
  webcamEnabled: boolean;
  microphoneEnabled: boolean;
  isStreaming: boolean;
  
  latestState: MultiModalState | null;
  emotionHistory: EmotionHistoryPoint[];
  
  wsConnected: boolean;
  apiConnected: boolean;
  
  error: string | null;
}

export interface AppActions {
  setSessionId: (id: string) => void;
  addMessage: (message: ChatMessage) => void;
  clearMessages: () => void;
  setIsTyping: (typing: boolean) => void;
  setCurrentTheme: (theme: AppState['currentTheme']) => void;
  setContentDensity: (density: AppState['contentDensity']) => void;
  
  setWebcamEnabled: (enabled: boolean) => void;
  setMicrophoneEnabled: (enabled: boolean) => void;
  setIsStreaming: (streaming: boolean) => void;
  
  setLatestState: (state: MultiModalState | null) => void;
  addEmotionHistory: (point: EmotionHistoryPoint) => void;
  
  setWsConnected: (connected: boolean) => void;
  setApiConnected: (connected: boolean) => void;
  
  setError: (error: string | null) => void;
  
  reset: () => void;
}
