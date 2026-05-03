import axios from 'axios';
import type { AdaptiveResponse, LearningPathRecommendation } from '@/types';

const API_BASE_URL = '';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

export const chatApi = {
  async sendMessage(message: string, sessionId?: string): Promise<{
    response: AdaptiveResponse;
    session_id: string;
  }> {
    const { data } = await api.post('/api/chat/send', {
      message,
      session_id: sessionId,
    });
    return data;
  },
  
  async createSession(userId?: string): Promise<string> {
    const { data } = await api.post('/api/chat/new-session', {
      user_id: userId,
    });
    return data.session_id;
  },
  
  async getHistory(sessionId: string) {
    const { data } = await api.get(`/api/chat/history/${sessionId}`);
    return data;
  },
  
  async getStats(sessionId: string) {
    const { data } = await api.get(`/api/chat/stats/${sessionId}`);
    return data;
  },
  
  async getLearningPath(currentTopic: string, sessionId: string): Promise<LearningPathRecommendation> {
    const { data } = await api.post('/api/chat/learning-path', {
      current_topic: currentTopic,
      session_id: sessionId,
    });
    return data;
  },
};

export const emotionApi = {
  async analyzeFrame(frameBase64: string, sessionId?: string) {
    const { data } = await api.post('/api/emotion/analyze-frame', {
      frame: frameBase64,
      session_id: sessionId,
    });
    return data;
  },
  
  async analyzeAudio(audioBase64: string, sessionId?: string) {
    const { data } = await api.post('/api/emotion/analyze-audio', {
      audio: audioBase64,
      session_id: sessionId,
    });
    return data;
  },
  
  async getState(sessionId: string) {
    const { data } = await api.get(`/api/emotion/state/${sessionId}`);
    return data;
  },
  
  async getStats(sessionId: string) {
    const { data } = await api.get(`/api/emotion/stats/${sessionId}`);
    return data;
  },
};

export const knowledgeApi = {
  async search(query: string, k = 5) {
    const { data } = await api.post('/api/knowledge/search', {
      query,
      k,
    });
    return data;
  },
  
  async addText(text: string, metadata?: Record<string, unknown>) {
    const { data } = await api.post('/api/knowledge/add-text', {
      text,
      metadata,
    });
    return data;
  },
  
  async getStats() {
    const { data } = await api.get('/api/knowledge/stats');
    return data;
  },
};

export const healthApi = {
  async check() {
    const { data } = await api.get('/health');
    return data;
  },
  
  async getConfig() {
    const { data } = await api.get('/api/config');
    return data;
  },
};

export default api;
