import { useRef, useEffect, useState, useCallback } from 'react';
import { Camera, CameraOff, Mic, MicOff, Loader2 } from 'lucide-react';
import { useAppStore } from '@/store';

interface WebcamCaptureProps {
  onFrame?: (base64: string) => void;
  frameInterval?: number;
}

export function WebcamCapture({ onFrame, frameInterval = 1000 }: WebcamCaptureProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  
  const { webcamEnabled, setWebcamEnabled, setError } = useAppStore();
  const [isInitializing, setIsInitializing] = useState(false);

  const stopCamera = useCallback(() => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(track => track.stop());
      streamRef.current = null;
    }
    
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    
    setWebcamEnabled(false);
  }, [setWebcamEnabled]);

  const captureFrame = useCallback(() => {
    if (!videoRef.current || !canvasRef.current || !onFrame) return;
    
    const video = videoRef.current;
    const canvas = canvasRef.current;
    
    if (video.readyState < 2) return;
    
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    
    const base64 = canvas.toDataURL('image/jpeg', 0.6);
    onFrame(base64);
  }, [onFrame]);

  const startCamera = useCallback(async () => {
    setIsInitializing(true);
    setError(null);
    
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: 'user',
        },
        audio: false,
      });
      
      streamRef.current = stream;
      
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      
      setWebcamEnabled(true);
      
      if (onFrame) {
        intervalRef.current = setInterval(captureFrame, frameInterval);
      }
      
    } catch (error) {
      const message = error instanceof Error ? error.message : '无法访问摄像头';
      setError(message);
      console.error('Camera error:', error);
    } finally {
      setIsInitializing(false);
    }
  }, [onFrame, frameInterval, captureFrame, setWebcamEnabled, setError]);

  useEffect(() => {
    return () => {
      stopCamera();
    };
  }, [stopCamera]);

  return (
    <div className="relative">
      <canvas ref={canvasRef} className="hidden" />
      
      <div className="relative rounded-xl overflow-hidden bg-gray-900 aspect-video">
        {webcamEnabled ? (
          <>
            <video
              ref={videoRef}
              className="w-full h-full object-cover transform mirror-x"
              autoPlay
              playsInline
              muted
              style={{ transform: 'scaleX(-1)' }}
            />
            <div className="absolute top-2 right-2 flex items-center gap-1 px-2 py-1 bg-green-500/80 rounded-full text-xs text-white">
              <div className="w-2 h-2 rounded-full bg-white animate-pulse" />
              录制中
            </div>
          </>
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center text-gray-400">
            <Camera size={48} className="mb-2" />
            <p className="text-sm">摄像头未启用</p>
          </div>
        )}
        
        {isInitializing && (
          <div className="absolute inset-0 bg-black/50 flex items-center justify-center">
            <Loader2 className="w-8 h-8 text-white animate-spin" />
          </div>
        )}
      </div>
      
      <button
        onClick={webcamEnabled ? stopCamera : startCamera}
        disabled={isInitializing}
        className={`
          mt-2 w-full flex items-center justify-center gap-2 px-4 py-2 rounded-lg
          font-medium transition-all
          ${webcamEnabled
            ? 'bg-red-100 text-red-600 hover:bg-red-200'
            : 'bg-blue-100 text-blue-600 hover:bg-blue-200'
          }
          disabled:opacity-50 disabled:cursor-not-allowed
        `}
      >
        {isInitializing ? (
          <Loader2 className="w-4 h-4 animate-spin" />
        ) : webcamEnabled ? (
          <CameraOff className="w-4 h-4" />
        ) : (
          <Camera className="w-4 h-4" />
        )}
        {isInitializing ? '启动中...' : webcamEnabled ? '关闭摄像头' : '开启摄像头'}
      </button>
    </div>
  );
}

interface MicrophoneCaptureProps {
  onAudio?: (base64: string) => void;
}

export function MicrophoneCapture({ onAudio }: MicrophoneCaptureProps) {
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const streamRef = useRef<MediaStream | null>(null);
  
  const { microphoneEnabled, setMicrophoneEnabled, setError } = useAppStore();
  const [isRecording, setIsRecording] = useState(false);
  const [isInitializing, setIsInitializing] = useState(false);

  const stopRecording = useCallback(() => {
    if (mediaRecorderRef.current && isRecording) {
      mediaRecorderRef.current.stop();
    }
    
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(track => track.stop());
      streamRef.current = null;
    }
    
    setIsRecording(false);
    setMicrophoneEnabled(false);
  }, [isRecording, setMicrophoneEnabled]);

  const startRecording = useCallback(async () => {
    setIsInitializing(true);
    setError(null);
    
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          sampleRate: 16000,
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      
      streamRef.current = stream;
      chunksRef.current = [];
      
      const mediaRecorder = new MediaRecorder(stream, {
        mimeType: 'audio/webm;codecs=opus',
      });
      
      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };
      
      mediaRecorder.onstop = async () => {
        if (onAudio && chunksRef.current.length > 0) {
          const blob = new Blob(chunksRef.current, { type: 'audio/webm' });
          
          const reader = new FileReader();
          reader.onload = () => {
            const base64 = reader.result as string;
            onAudio(base64);
          };
          reader.readAsDataURL(blob);
          
          chunksRef.current = [];
        }
      };
      
      mediaRecorderRef.current = mediaRecorder;
      mediaRecorder.start(1000);
      
      setIsRecording(true);
      setMicrophoneEnabled(true);
      
    } catch (error) {
      const message = error instanceof Error ? error.message : '无法访问麦克风';
      setError(message);
      console.error('Microphone error:', error);
    } finally {
      setIsInitializing(false);
    }
  }, [onAudio, setMicrophoneEnabled, setError]);

  useEffect(() => {
    let interval: ReturnType<typeof setInterval>;
    
    if (isRecording && onAudio) {
      interval = setInterval(() => {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
          mediaRecorderRef.current.requestData();
        }
      }, 3000);
    }
    
    return () => {
      if (interval) clearInterval(interval);
    };
  }, [isRecording, onAudio]);

  useEffect(() => {
    return () => {
      stopRecording();
    };
  }, [stopRecording]);

  return (
    <button
      onClick={microphoneEnabled ? stopRecording : startRecording}
      disabled={isInitializing}
      className={`
        flex items-center justify-center gap-2 px-4 py-2 rounded-lg
        font-medium transition-all w-full
        ${microphoneEnabled
          ? 'bg-red-100 text-red-600 hover:bg-red-200'
          : 'bg-blue-100 text-blue-600 hover:bg-blue-200'
        }
        disabled:opacity-50 disabled:cursor-not-allowed
      `}
    >
      {isInitializing ? (
        <Loader2 className="w-4 h-4 animate-spin" />
      ) : microphoneEnabled ? (
        <div className="relative">
          <MicOff className="w-4 h-4" />
          {isRecording && (
            <div className="absolute -top-1 -right-1 w-2 h-2 bg-red-500 rounded-full animate-pulse recording-indicator" />
          )}
        </div>
      ) : (
        <Mic className="w-4 h-4" />
      )}
      {isInitializing ? '启动中...' : microphoneEnabled ? '关闭麦克风' : '开启麦克风'}
    </button>
  );
}
