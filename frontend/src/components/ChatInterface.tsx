import { useState, useRef, useEffect, useCallback } from 'react';
import { Send, Bot, User, RefreshCw, Lightbulb } from 'lucide-react';
import { useAppStore, selectMessages, selectCurrentTheme } from '@/store';
import { chatApi } from '@/services/api';
import type { ChatMessage, AdaptiveResponse } from '@/types';

export function ChatInterface() {
  const messages = useAppStore(selectMessages);
  const theme = useAppStore(selectCurrentTheme);
  const {
    sessionId,
    setSessionId,
    addMessage,
    isTyping,
    setIsTyping,
    latestState,
    setCurrentTheme,
    setContentDensity,
  } = useAppStore();

  const [inputValue, setInputValue] = useState('');
  const [isSending, setIsSending] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages, isTyping, scrollToBottom]);

  const handleSend = async () => {
    if (!inputValue.trim() || isSending) return;

    const userMessage: ChatMessage = {
      id: `msg_${Date.now()}`,
      role: 'user',
      content: inputValue.trim(),
      timestamp: new Date().toISOString(),
      emotionContext: latestState ? {
        focusScore: latestState.overall_focus,
        confusionScore: latestState.overall_confusion,
        engagementScore: latestState.overall_engagement,
      } : undefined,
      learningState: latestState?.learning_state,
    };

    addMessage(userMessage);
    setInputValue('');
    setIsSending(true);
    setIsTyping(true);

    try {
      const response = await chatApi.sendMessage(
        userMessage.content,
        sessionId || undefined
      );

      if (!sessionId) {
        setSessionId(response.session_id);
      }

      applyAdaptiveResponse(response.response);

      const assistantMessage: ChatMessage = {
        id: `msg_${Date.now() + 1}`,
        role: 'assistant',
        content: response.response.message,
        timestamp: new Date().toISOString(),
        learningState: response.response.learning_state,
      };

      addMessage(assistantMessage);

    } catch (error) {
      console.error('Send message error:', error);
      
      const errorMessage: ChatMessage = {
        id: `msg_${Date.now() + 1}`,
        role: 'assistant',
        content: '抱歉，发生了一些问题。请稍后再试。',
        timestamp: new Date().toISOString(),
      };
      addMessage(errorMessage);
    } finally {
      setIsSending(false);
      setIsTyping(false);
    }
  };

  const applyAdaptiveResponse = (response: AdaptiveResponse) => {
    const themeMap: Record<string, 'default' | 'calming' | 'energizing' | 'focused'> = {
      default: 'default',
      calming: 'calming',
      energizing: 'energizing',
      focused: 'focused',
    };
    setCurrentTheme(themeMap[response.ui_color_suggestion] || 'default');

    const densityMap: Record<string, 'sparse' | 'normal' | 'dense'> = {
      sparse: 'sparse',
      normal: 'normal',
      dense: 'dense',
    };
    setContentDensity(densityMap[response.content_density] || 'normal');
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const getDensityClasses = () => {
    const { contentDensity } = useAppStore.getState();
    switch (contentDensity) {
      case 'sparse':
        return 'space-y-6';
      case 'dense':
        return 'space-y-2';
      default:
        return 'space-y-4';
    }
  };

  return (
    <div className="flex flex-col h-full bg-white rounded-xl shadow-sm border overflow-hidden">
      <div className="p-4 border-b bg-gray-50">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Bot className="w-6 h-6 text-blue-500" />
            <h2 className="font-semibold">学习伴侣</h2>
          </div>
          {theme !== 'default' && (
            <span className="text-xs px-2 py-1 bg-blue-100 text-blue-600 rounded-full">
              自适应模式: {theme === 'calming' ? '平静' : theme === 'energizing' ? '活力' : '专注'}
            </span>
          )}
        </div>
      </div>

      <div className={`flex-1 overflow-y-auto p-4 ${getDensityClasses()}`}>
        {messages.length === 0 ? (
          <div className="text-center py-12 text-gray-400">
            <Lightbulb size={48} className="mx-auto mb-4 opacity-50" />
            <p className="text-lg mb-2">开始学习之旅</p>
            <p className="text-sm">发送消息，我会根据您的情绪状态提供个性化帮助</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {['什么是机器学习？', '解释一下神经网络', '给我一个编程练习'].map((suggestion) => (
                <button
                  key={suggestion}
                  onClick={() => setInputValue(suggestion)}
                  className="text-sm px-3 py-1.5 bg-gray-100 hover:bg-gray-200 rounded-full text-gray-600 transition-colors"
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((message) => (
            <MessageBubble key={message.id} message={message} />
          ))
        )}

        {isTyping && (
          <div className="flex items-start gap-3">
            <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center flex-shrink-0">
              <Bot size={18} className="text-blue-500" />
            </div>
            <div className="bg-gray-100 rounded-2xl rounded-tl-sm px-4 py-3">
              <div className="flex items-center gap-1">
                <span className="w-2 h-2 bg-gray-400 rounded-full typing-dot" />
                <span className="w-2 h-2 bg-gray-400 rounded-full typing-dot" />
                <span className="w-2 h-2 bg-gray-400 rounded-full typing-dot" />
              </div>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {messages.length > 0 && messages[messages.length - 1]?.role === 'assistant' && (
        <div className="px-4 py-2 border-t bg-gray-50">
          <p className="text-xs text-gray-500 mb-1">试试问：</p>
          <div className="flex gap-2 overflow-x-auto pb-1">
            {['继续讲解', '举个例子', '我明白了', '换个话题'].map((suggestion) => (
              <button
                key={suggestion}
                onClick={() => setInputValue(suggestion)}
                className="whitespace-nowrap text-sm px-3 py-1 bg-white hover:bg-blue-50 border rounded-full text-gray-600 hover:text-blue-600 hover:border-blue-200 transition-all"
              >
                {suggestion}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="p-4 border-t bg-white">
        <div className="flex items-end gap-2">
          <div className="flex-1 relative">
            <textarea
              ref={textareaRef}
              value={inputValue}
              onChange={(e) => {
                setInputValue(e.target.value);
                e.target.style.height = 'auto';
                e.target.style.height = Math.min(e.target.scrollHeight, 120) + 'px';
              }}
              onKeyDown={handleKeyDown}
              placeholder="输入您的问题..."
              className="w-full resize-none px-4 py-3 pr-12 border rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent max-h-30"
              rows={1}
              disabled={isSending}
            />
            {inputValue && (
              <button
                onClick={() => setInputValue('')}
                className="absolute right-3 bottom-3 text-gray-400 hover:text-gray-600"
              >
                <RefreshCw size={16} />
              </button>
            )}
          </div>
          <button
            onClick={handleSend}
            disabled={!inputValue.trim() || isSending}
            className={`
              p-3 rounded-xl transition-all
              ${inputValue.trim() && !isSending
                ? 'bg-blue-500 text-white hover:bg-blue-600 shadow-sm'
                : 'bg-gray-100 text-gray-400 cursor-not-allowed'
              }
            `}
          >
            {isSending ? (
              <RefreshCw size={20} className="animate-spin" />
            ) : (
              <Send size={20} />
            )}
          </button>
        </div>
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user';

  const formatTime = (timestamp: string) => {
    const date = new Date(timestamp);
    return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
  };

  return (
    <div className={`flex items-start gap-3 message-bubble ${isUser ? 'flex-row-reverse' : ''}`}>
      <div className={`
        w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0
        ${isUser ? 'bg-green-100' : 'bg-blue-100'}
      `}>
        {isUser ? (
          <User size={18} className="text-green-500" />
        ) : (
          <Bot size={18} className="text-blue-500" />
        )}
      </div>

      <div className={`max-w-[80%] ${isUser ? 'items-end' : 'items-start'}`}>
        <div className={`
          px-4 py-3 rounded-2xl
          ${isUser
            ? 'bg-blue-500 text-white rounded-tr-sm'
            : 'bg-gray-100 text-gray-800 rounded-tl-sm'
          }
        `}>
          <p className="whitespace-pre-wrap">{message.content}</p>
        </div>
        
        <div className={`flex items-center gap-2 mt-1 text-xs text-gray-400 ${isUser ? 'justify-end' : ''}`}>
          <span>{formatTime(message.timestamp)}</span>
          {message.learningState && (
            <span className="text-gray-300">•</span>
          )}
          {message.learningState && (
            <span className="text-gray-400 capitalize">
              {message.learningState}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
