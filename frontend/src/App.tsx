import { useEffect, useCallback, useState } from 'react';
import { Settings, Wifi, WifiOff, X, AlertCircle, ChevronRight } from 'lucide-react';
import { useAppStore, selectCurrentTheme } from '@/store';
import { WebcamCapture, MicrophoneCapture } from '@/components/MediaCapture';
import { EmotionStatus } from '@/components/EmotionStatus';
import { ChatInterface } from '@/components/ChatInterface';
import WebSocketService from '@/services/websocket';
import { healthApi } from '@/services/api';
import type { MultiModalState, EmotionHistoryPoint } from '@/types';

let wsService: WebSocketService | null = null;

export default function App() {
  const theme = useAppStore(selectCurrentTheme);
  const {
    clientId,
    sessionId,
    wsConnected,
    setWsConnected,
    setSessionId,
    setLatestState,
    addEmotionHistory,
    error,
    setError,
    webcamEnabled,
    microphoneEnabled,
    isStreaming,
    setIsStreaming,
  } = useAppStore();

  const [showSidebar, setShowSidebar] = useState(true);
  const [apiHealth, setApiHealth] = useState<{ healthy: boolean; services: Record<string, boolean> } | null>(null);

  useEffect(() => {
    document.documentElement.className = `theme-${theme}`;
  }, [theme]);

  useEffect(() => {
    checkApiHealth();
  }, []);

  const checkApiHealth = async () => {
    try {
      const result = await healthApi.check();
      setApiHealth({
        healthy: result.status === 'healthy',
        services: result.services,
      });
    } catch (error) {
      console.error('API health check failed:', error);
      setApiHealth({
        healthy: false,
        services: {},
      });
    }
  };

  useEffect(() => {
    if (!wsService) {
      wsService = new WebSocketService(clientId);
    }

    wsService.setHandlers({
      onConnected: (sessionId) => {
        setWsConnected(true);
        setSessionId(sessionId);
      },
      onDisconnected: () => {
        setWsConnected(false);
      },
      onError: (errorMsg) => {
        setError(errorMsg);
      },
      onStateUpdate: (state: MultiModalState) => {
        setLatestState(state);
        
        const historyPoint: EmotionHistoryPoint = {
          timestamp: state.timestamp,
          focus: state.overall_focus,
          confusion: state.overall_confusion,
          engagement: state.overall_engagement,
        };
        addEmotionHistory(historyPoint);
      },
    });

    connectWebSocket();

    return () => {
      if (wsService) {
        wsService.disconnect();
      }
    };
  }, [clientId, setWsConnected, setSessionId, setLatestState, addEmotionHistory, setError]);

  const connectWebSocket = async () => {
    if (!wsService) return;

    try {
      await wsService.connect(sessionId || undefined);
    } catch (error) {
      console.error('WebSocket connection failed:', error);
    }
  };

  const handleFrame = useCallback((base64: string) => {
    if (wsService && wsService.isConnected()) {
      wsService.sendFrame(base64);
    }
  }, []);

  const handleAudio = useCallback((base64: string) => {
    if (wsService && wsService.isConnected()) {
      wsService.sendAudio(base64);
    }
  }, []);

  useEffect(() => {
    setIsStreaming(webcamEnabled || microphoneEnabled);
  }, [webcamEnabled, microphoneEnabled, setIsStreaming]);

  const themeBgColors = {
    default: 'bg-slate-50',
    calming: 'bg-green-50',
    energizing: 'bg-orange-50',
    focused: 'bg-indigo-50',
  };

  return (
    <div className={`min-h-screen ${themeBgColors[theme as keyof typeof themeBgColors]} transition-colors duration-300`}>
      <header className="bg-white/80 backdrop-blur-sm border-b sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center">
              <span className="text-white font-bold text-lg">AI</span>
            </div>
            <div>
              <h1 className="text-lg font-bold text-gray-800">情绪感知学习伴侣</h1>
              <p className="text-xs text-gray-500">Emotion-Aware Learning Companion</p>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2">
              <StatusIndicator
                label="API"
                connected={apiHealth?.healthy || false}
              />
              <StatusIndicator
                label="WebSocket"
                connected={wsConnected}
              />
              <StatusIndicator
                label="流"
                connected={isStreaming}
              />
            </div>

            <button
              onClick={() => setShowSidebar(!showSidebar)}
              className="p-2 rounded-lg hover:bg-gray-100 transition-colors"
            >
              <Settings size={20} className="text-gray-600" />
            </button>
          </div>
        </div>
      </header>

      {error && (
        <div className="bg-red-50 border-b border-red-200 px-4 py-2">
          <div className="max-w-7xl mx-auto flex items-center justify-between">
            <div className="flex items-center gap-2 text-red-600 text-sm">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
            <button
              onClick={() => setError(null)}
              className="text-red-400 hover:text-red-600"
            >
              <X size={16} />
            </button>
          </div>
        </div>
      )}

      <main className="max-w-7xl mx-auto p-4">
        <div className="flex gap-4 h-[calc(100vh-140px)]">
          <div className={`transition-all duration-300 ${showSidebar ? 'w-80' : 'w-0 overflow-hidden'}`}>
            <div className="h-full space-y-4 overflow-y-auto pr-2">
              <div className="bg-white rounded-xl shadow-sm border p-5">
                <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
                  <Settings size={20} />
                  设备设置
                </h3>
                
                <div className="space-y-4">
                  <div>
                    <h4 className="text-sm font-medium text-gray-700 mb-2">摄像头</h4>
                    <WebcamCapture onFrame={handleFrame} frameInterval={1500} />
                  </div>
                  
                  <div>
                    <h4 className="text-sm font-medium text-gray-700 mb-2">麦克风</h4>
                    <MicrophoneCapture onAudio={handleAudio} />
                  </div>
                </div>

                {!webcamEnabled && !microphoneEnabled && (
                  <div className="mt-4 p-3 bg-blue-50 rounded-lg">
                    <p className="text-sm text-blue-700">
                      <span className="font-medium">提示：</span>
                      开启摄像头或麦克风后，系统将实时分析您的情绪状态并调整教学方式。
                    </p>
                  </div>
                )}
              </div>

              <EmotionStatus />
            </div>
          </div>

          {showSidebar && (
            <button
              onClick={() => setShowSidebar(false)}
              className="absolute left-0 top-1/2 -translate-y-1/2 z-10 p-2 bg-white rounded-r-lg shadow-md border border-l-0 hover:bg-gray-50 transition-colors hidden lg:flex"
            >
              <ChevronRight size={20} className="text-gray-600" />
            </button>
          )}

          <div className="flex-1 min-w-0">
            <ChatInterface />
          </div>
        </div>
      </main>
    </div>
  );
}

function StatusIndicator({ label, connected }: { label: string; connected: boolean }) {
  return (
    <div className="flex items-center gap-1.5">
      {connected ? (
        <Wifi size={14} className="text-green-500" />
      ) : (
        <WifiOff size={14} className="text-gray-400" />
      )}
      <span className={`text-xs font-medium ${connected ? 'text-green-600' : 'text-gray-400'}`}>
        {label}
      </span>
    </div>
  );
}
