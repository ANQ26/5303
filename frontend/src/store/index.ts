import { create } from 'zustand';
import type { AppState, AppActions, EmotionHistoryPoint, ChatMessage, MultiModalState } from '@/types';

const generateClientId = (): string => {
  return `web_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
};

const initialState: AppState = {
  sessionId: null,
  clientId: generateClientId(),
  messages: [],
  isTyping: false,
  currentTheme: 'default',
  contentDensity: 'normal',
  
  webcamEnabled: false,
  microphoneEnabled: false,
  isStreaming: false,
  
  latestState: null,
  emotionHistory: [],
  
  wsConnected: false,
  apiConnected: false,
  
  error: null,
};

export const useAppStore = create<AppState & AppActions>((set) => ({
  ...initialState,
  
  setSessionId: (id) => set({ sessionId: id }),
  
  addMessage: (message) => set((state) => ({
    messages: [...state.messages, message],
  })),
  
  clearMessages: () => set({ messages: [] }),
  
  setIsTyping: (typing) => set({ isTyping: typing }),
  
  setCurrentTheme: (theme) => set({ currentTheme: theme }),
  
  setContentDensity: (density) => set({ contentDensity: density }),
  
  setWebcamEnabled: (enabled) => set({ webcamEnabled: enabled }),
  
  setMicrophoneEnabled: (enabled) => set({ microphoneEnabled: enabled }),
  
  setIsStreaming: (streaming) => set({ isStreaming: streaming }),
  
  setLatestState: (state) => set({ latestState: state }),
  
  addEmotionHistory: (point) => set((state) => {
    const maxHistory = 100;
    const newHistory = [...state.emotionHistory, point];
    if (newHistory.length > maxHistory) {
      return { emotionHistory: newHistory.slice(-maxHistory) };
    }
    return { emotionHistory: newHistory };
  }),
  
  setWsConnected: (connected) => set({ wsConnected: connected }),
  
  setApiConnected: (connected) => set({ apiConnected: connected }),
  
  setError: (error) => set({ error }),
  
  reset: () => set(initialState),
}));

export const selectMessages = (state: AppState) => state.messages;
export const selectCurrentTheme = (state: AppState) => state.currentTheme;
export const selectLatestState = (state: AppState) => state.latestState;
export const selectEmotionHistory = (state: AppState) => state.emotionHistory;
