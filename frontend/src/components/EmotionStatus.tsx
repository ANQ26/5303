import { useState, useEffect, useRef } from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import {
  Brain,
  Zap,
  AlertTriangle,
  Heart,
  Smile,
  Frown,
  Meh,
  ThumbsUp,
  ThumbsDown,
  Sparkles,
} from 'lucide-react';
import { useAppStore, selectLatestState, selectEmotionHistory } from '@/store';
import type { MultiModalState, EmotionHistoryPoint } from '@/types';

const emotionIcons: Record<string, React.ReactNode> = {
  happy: <Smile className="text-green-500" />,
  sad: <Frown className="text-blue-500" />,
  angry: <Frown className="text-red-500" />,
  fear: <AlertTriangle className="text-orange-500" />,
  surprise: <Sparkles className="text-yellow-500" />,
  disgust: <Meh className="text-gray-500" />,
  neutral: <Meh className="text-gray-400" />,
  confused: <AlertTriangle className="text-yellow-500" />,
  focused: <Brain className="text-indigo-500" />,
  bored: <ThumbsDown className="text-gray-400" />,
};

const learningStateLabels: Record<string, { label: string; color: string; icon: React.ReactNode }> = {
  understanding: { label: '理解中', color: 'bg-green-100 text-green-700', icon: <ThumbsUp size={16} /> },
  confused: { label: '困惑', color: 'bg-yellow-100 text-yellow-700', icon: <AlertTriangle size={16} /> },
  focused: { label: '专注', color: 'bg-blue-100 text-blue-700', icon: <Brain size={16} /> },
  bored: { label: '无聊', color: 'bg-gray-100 text-gray-700', icon: <ThumbsDown size={16} /> },
  frustrated: { label: '沮丧', color: 'bg-red-100 text-red-700', icon: <Frown size={16} /> },
  excited: { label: '兴奋', color: 'bg-purple-100 text-purple-700', icon: <Sparkles size={16} /> },
};

export function EmotionStatus() {
  const latestState = useAppStore(selectLatestState);
  const emotionHistory = useAppStore(selectEmotionHistory);

  if (!latestState) {
    return (
      <div className="bg-white rounded-xl shadow-sm border p-6">
        <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
          <Heart size={20} />
          情绪状态
        </h3>
        <div className="text-center text-gray-400 py-8">
          <Meh size={48} className="mx-auto mb-2 opacity-50" />
          <p>暂无情绪数据</p>
          <p className="text-sm mt-1">请开启摄像头以开始分析</p>
        </div>
      </div>
    );
  }

  const learningInfo = learningStateLabels[latestState.learning_state] || {
    label: '未知',
    color: 'bg-gray-100 text-gray-700',
    icon: <Meh size={16} />,
  };

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-xl shadow-sm border p-5">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-lg font-semibold flex items-center gap-2">
            <Heart size={20} />
            当前状态
          </h3>
          <span className={`inline-flex items-center gap-1 px-3 py-1 rounded-full text-sm font-medium ${learningInfo.color}`}>
            {learningInfo.icon}
            {learningInfo.label}
          </span>
        </div>

        <div className="flex items-center gap-4 mb-4">
          <div className="flex items-center gap-2">
            {emotionIcons[latestState.dominant_emotion] || <Meh />}
            <span className="text-sm text-gray-600">
              {latestState.dominant_emotion || 'neutral'}
            </span>
          </div>
        </div>

        <div className="space-y-3">
          <ScoreIndicator
            label="专注度"
            score={latestState.overall_focus}
            icon={<Brain size={16} />}
            color="blue"
          />
          <ScoreIndicator
            label="困惑度"
            score={latestState.overall_confusion}
            icon={<AlertTriangle size={16} />}
            color="yellow"
          />
          <ScoreIndicator
            label="参与度"
            score={latestState.overall_engagement}
            icon={<Zap size={16} />}
            color="green"
          />
        </div>
      </div>

      {emotionHistory.length > 1 && (
        <div className="bg-white rounded-xl shadow-sm border p-5">
          <h3 className="text-lg font-semibold mb-4">情绪趋势</h3>
          <EmotionChart data={emotionHistory.slice(-50)} />
        </div>
      )}

      {latestState.facial && (
        <div className="bg-white rounded-xl shadow-sm border p-5">
          <h4 className="text-sm font-semibold text-gray-600 mb-3">表情分析详情</h4>
          <div className="grid grid-cols-2 gap-3">
            {latestState.facial.emotion_scores &&
              Object.entries(latestState.facial.emotion_scores)
                .filter(([_, score]) => score > 0.1)
                .sort((a, b) => b[1] - a[1])
                .slice(0, 4)
                .map(([emotion, score]) => (
                  <div key={emotion} className="flex items-center justify-between text-sm">
                    <span className="text-gray-600">{emotion}</span>
                    <div className="w-24 h-2 bg-gray-100 rounded-full overflow-hidden">
                      <div
                        className="h-full bg-blue-500 transition-all"
                        style={{ width: `${score * 100}%` }}
                      />
                    </div>
                  </div>
                ))}
          </div>
        </div>
      )}
    </div>
  );
}

function ScoreIndicator({
  label,
  score,
  icon,
  color,
}: {
  label: string;
  score: number;
  icon: React.ReactNode;
  color: 'blue' | 'yellow' | 'green' | 'red';
}) {
  const colorClasses = {
    blue: 'bg-blue-500',
    yellow: 'bg-yellow-500',
    green: 'bg-green-500',
    red: 'bg-red-500',
  };

  const percentage = Math.round(score * 100);

  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <div className="flex items-center gap-1 text-sm text-gray-600">
          {icon}
          {label}
        </div>
        <span className="text-sm font-medium">{percentage}%</span>
      </div>
      <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
        <div
          className={`h-full ${colorClasses[color]} transition-all duration-300`}
          style={{ width: `${percentage}%` }}
        />
      </div>
    </div>
  );
}

function EmotionChart({ data }: { data: EmotionHistoryPoint[] }) {
  const chartData = data.map((point, index) => ({
    name: `${index}`,
    专注度: Math.round(point.focus * 100),
    困惑度: Math.round(point.confusion * 100),
    参与度: Math.round(point.engagement * 100),
  }));

  return (
    <div className="chart-container">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={chartData}>
          <defs>
            <linearGradient id="focusGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#3B82F6" stopOpacity={0.3} />
              <stop offset="95%" stopColor="#3B82F6" stopOpacity={0} />
            </linearGradient>
            <linearGradient id="confusionGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#EAB308" stopOpacity={0.3} />
              <stop offset="95%" stopColor="#EAB308" stopOpacity={0} />
            </linearGradient>
            <linearGradient id="engagementGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#22C55E" stopOpacity={0.3} />
              <stop offset="95%" stopColor="#22C55E" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" />
          <XAxis dataKey="name" hide />
          <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} />
          <Tooltip
            contentStyle={{
              backgroundColor: 'white',
              border: '1px solid #E5E7EB',
              borderRadius: '8px',
              fontSize: '12px',
            }}
          />
          <Area
            type="monotone"
            dataKey="专注度"
            stroke="#3B82F6"
            fillOpacity={1}
            fill="url(#focusGradient)"
            strokeWidth={2}
          />
          <Area
            type="monotone"
            dataKey="困惑度"
            stroke="#EAB308"
            fillOpacity={1}
            fill="url(#confusionGradient)"
            strokeWidth={2}
          />
          <Area
            type="monotone"
            dataKey="参与度"
            stroke="#22C55E"
            fillOpacity={1}
            fill="url(#engagementGradient)"
            strokeWidth={2}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
