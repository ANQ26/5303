import type { MultiModalState, FacialAnalysisResult, VoiceAnalysisResult } from '@/types';

interface WebSocketMessage {
  type: string;
  data?: Record<string, unknown>;
  timestamp?: string;
}

interface WebSocketHandlers {
  onConnected?: (sessionId: string) => void;
  onDisconnected?: () => void;
  onError?: (error: string) => void;
  onFacialAnalysis?: (result: FacialAnalysisResult) => void;
  onVoiceAnalysis?: (result: VoiceAnalysisResult) => void;
  onStateUpdate?: (state: MultiModalState) => void;
  onPong?: () => void;
  onMessage?: (message: WebSocketMessage) => void;
}

class WebSocketService {
  private ws: WebSocket | null = null;
  private clientId: string;
  private sessionId: string | null = null;
  private handlers: WebSocketHandlers = {};
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 5;
  private reconnectDelay = 3000;
  private isManualDisconnect = false;
  private pingInterval: ReturnType<typeof setInterval> | null = null;

  constructor(clientId: string) {
    this.clientId = clientId;
  }

  setHandlers(handlers: WebSocketHandlers) {
    this.handlers = { ...this.handlers, ...handlers };
  }

  setSessionId(sessionId: string) {
    this.sessionId = sessionId;
  }

  connect(sessionId?: string): Promise<void> {
    return new Promise((resolve, reject) => {
      if (sessionId) {
        this.sessionId = sessionId;
      }

      this.isManualDisconnect = false;
      this.reconnectAttempts = 0;

      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const host = window.location.host;
      let url = `${protocol}//${host}/ws?client_id=${encodeURIComponent(this.clientId)}`;
      
      if (this.sessionId) {
        url += `&session_id=${encodeURIComponent(this.sessionId)}`;
      }

      this.ws = new WebSocket(url);

      this.ws.onopen = () => {
        this.startPing();
        this.reconnectAttempts = 0;
      };

      this.ws.onmessage = (event) => {
        try {
          const message: WebSocketMessage = JSON.parse(event.data);
          this.handleMessage(message);
          
          if (message.type === 'connected' && message.data) {
            const sessionId = message.data.session_id as string;
            if (sessionId) {
              this.sessionId = sessionId;
              this.handlers.onConnected?.(sessionId);
            }
            resolve();
          }
          
          if (message.type === 'pong') {
            this.handlers.onPong?.();
          }
          
        } catch (error) {
          console.error('WebSocket message parsing error:', error);
        }
      };

      this.ws.onclose = (event) => {
        this.stopPing();
        
        if (!this.isManualDisconnect && this.reconnectAttempts < this.maxReconnectAttempts) {
          this.reconnectAttempts++;
          console.log(`WebSocket reconnect attempt ${this.reconnectAttempts}...`);
          
          setTimeout(() => {
            this.connect();
          }, this.reconnectDelay * this.reconnectAttempts);
        } else {
          this.handlers.onDisconnected?.();
          if (!this.isManualDisconnect) {
            reject(new Error('WebSocket connection failed'));
          }
        }
      };

      this.ws.onerror = (error) => {
        console.error('WebSocket error:', error);
        this.handlers.onError?.('WebSocket连接错误');
      };
    });
  }

  disconnect() {
    this.isManualDisconnect = true;
    this.stopPing();
    
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  private startPing() {
    this.pingInterval = setInterval(() => {
      this.send({ type: 'ping' });
    }, 25000);
  }

  private stopPing() {
    if (this.pingInterval) {
      clearInterval(this.pingInterval);
      this.pingInterval = null;
    }
  }

  private handleMessage(message: WebSocketMessage) {
    this.handlers.onMessage?.(message);

    if (message.type === 'analysis' && message.data) {
      const analysisType = message.data.type;
      
      if (analysisType === 'facial') {
        this.handlers.onFacialAnalysis?.(message.data.result as FacialAnalysisResult);
      } else if (analysisType === 'voice') {
        this.handlers.onVoiceAnalysis?.(message.data.result as VoiceAnalysisResult);
      }
    }

    if (message.type === 'state' && message.data) {
      const state = message.data as unknown as MultiModalState;
      if ('overall_focus' in state) {
        this.handlers.onStateUpdate?.(state);
      }
    }
  }

  send(message: WebSocketMessage) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(message));
    }
  }

  sendFrame(frameBase64: string) {
    this.send({
      type: 'frame',
      data: { frame: frameBase64 },
    });
  }

  sendAudio(audioBase64: string) {
    this.send({
      type: 'audio',
      data: { audio: audioBase64 },
    });
  }

  requestState() {
    this.send({
      type: 'state',
      data: {},
    });
  }

  bindSession(sessionId: string) {
    this.sessionId = sessionId;
    this.send({
      type: 'bind_session',
      data: { session_id: sessionId },
    });
  }

  isConnected(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN;
  }
}

export default WebSocketService;
