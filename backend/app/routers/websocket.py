"""
WebSocket实时通信路由
WebSocket Real-time Communication Routes
"""

import json
import base64
from datetime import datetime
from typing import Dict, Set, Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, Query
from fastapi.responses import HTMLResponse
import asyncio

from backend.app.models import (
    WebSocketMessage,
    WebSocketResponse,
    FacialAnalysisResult,
    VoiceAnalysisResult,
    MultiModalState
)
from backend.app.services import (
    expression_analyzer,
    voice_emotion_analyzer,
    session_manager
)

router = APIRouter(tags=["WebSocket"])


class ConnectionManager:
    """WebSocket连接管理器"""
    
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.session_mappings: Dict[str, str] = {}
        self._lock = asyncio.Lock()
    
    async def connect(self, websocket: WebSocket, client_id: str):
        """接受连接"""
        await websocket.accept()
        async with self._lock:
            self.active_connections[client_id] = websocket
    
    async def disconnect(self, client_id: str):
        """断开连接"""
        async with self._lock:
            if client_id in self.active_connections:
                del self.active_connections[client_id]
            if client_id in self.session_mappings:
                session_id = self.session_mappings[client_id]
                del self.session_mappings[client_id]
    
    async def bind_session(self, client_id: str, session_id: str):
        """绑定客户端到会话"""
        async with self._lock:
            self.session_mappings[client_id] = session_id
    
    async def get_session_id(self, client_id: str) -> Optional[str]:
        """获取客户端绑定的会话ID"""
        async with self._lock:
            return self.session_mappings.get(client_id)
    
    async def send_message(self, client_id: str, message: dict):
        """发送消息到指定客户端"""
        async with self._lock:
            if client_id in self.active_connections:
                try:
                    await self.active_connections[client_id].send_json(message)
                except Exception:
                    pass
    
    async def broadcast(self, message: dict):
        """广播消息到所有客户端"""
        async with self._lock:
            for client_id, websocket in list(self.active_connections.items()):
                try:
                    await websocket.send_json(message)
                except Exception:
                    pass


manager = ConnectionManager()


def _serialize_state(state: MultiModalState) -> dict:
    """序列化状态对象"""
    data = state.model_dump()
    
    data["timestamp"] = data["timestamp"].isoformat()
    
    if data.get("learning_state"):
        data["learning_state"] = data["learning_state"].value
    if data.get("dominant_emotion"):
        data["dominant_emotion"] = data["dominant_emotion"].value
    
    if data.get("facial"):
        data["facial"]["timestamp"] = data["facial"]["timestamp"].isoformat()
        if data["facial"].get("primary_emotion"):
            data["facial"]["primary_emotion"] = data["facial"]["primary_emotion"].value
        if data["facial"].get("emotion_scores"):
            data["facial"]["emotion_scores"] = {
                k.value: v for k, v in data["facial"]["emotion_scores"].items()
            }
    
    if data.get("voice"):
        data["voice"]["timestamp"] = data["voice"]["timestamp"].isoformat()
        if data["voice"].get("primary_emotion"):
            data["voice"]["primary_emotion"] = data["voice"]["primary_emotion"].value
        if data["voice"].get("emotion_scores"):
            data["voice"]["emotion_scores"] = {
                k.value: v for k, v in data["voice"]["emotion_scores"].items()
            }
    
    return data


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    client_id: str = Query(...),
    session_id: Optional[str] = Query(None)
):
    """
    WebSocket实时通信端点
    
    支持的消息类型:
    - "frame": 图像帧数据，用于表情分析
    - "audio": 音频数据，用于语音情绪分析
    - "text": 文本消息，用于聊天
    - "ping": 心跳检测
    - "state": 请求当前状态
    
    返回的消息类型:
    - "analysis": 分析结果（表情/语音）
    - "response": 聊天响应
    - "state": 多模态状态更新
    - "error": 错误信息
    """
    await manager.connect(websocket, client_id)
    
    try:
        if session_id:
            await manager.bind_session(client_id, session_id)
        else:
            session_id = await session_manager.create_session()
            await manager.bind_session(client_id, session_id)
        
        await manager.send_message(client_id, {
            "type": "connected",
            "data": {
                "client_id": client_id,
                "session_id": session_id,
                "timestamp": datetime.now().isoformat()
            }
        })
        
        while True:
            try:
                data = await asyncio.wait_for(
                    websocket.receive_json(),
                    timeout=settings.WEBSOCKET_PING_INTERVAL
                )
            except asyncio.TimeoutError:
                await manager.send_message(client_id, {
                    "type": "ping",
                    "data": {"timestamp": datetime.now().isoformat()}
                })
                continue
            
            message_type = data.get("type", "unknown")
            message_data = data.get("data", {})
            
            if message_type == "ping":
                await manager.send_message(client_id, {
                    "type": "pong",
                    "data": {"timestamp": datetime.now().isoformat()}
                })
            
            elif message_type == "frame":
                await _handle_frame_message(client_id, session_id, message_data)
            
            elif message_type == "audio":
                await _handle_audio_message(client_id, session_id, message_data)
            
            elif message_type == "state":
                await _handle_state_request(client_id, session_id)
            
            elif message_type == "bind_session":
                new_session_id = message_data.get("session_id")
                if new_session_id:
                    await manager.bind_session(client_id, new_session_id)
                    session_id = new_session_id
                    await manager.send_message(client_id, {
                        "type": "session_bound",
                        "data": {"session_id": session_id}
                    })
            
            else:
                await manager.send_message(client_id, {
                    "type": "error",
                    "data": {"message": f"未知的消息类型: {message_type}"}
                })
    
    except WebSocketDisconnect:
        await manager.disconnect(client_id)
    
    except Exception as e:
        try:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {"message": str(e)}
            })
        except:
            pass
        await manager.disconnect(client_id)


async def _handle_frame_message(client_id: str, session_id: str, data: dict):
    """处理图像帧消息"""
    try:
        frame_b64 = data.get("frame", "")
        if not frame_b64:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {"message": "缺少图像帧数据"}
            })
            return
        
        result = expression_analyzer.analyze_base64_frame(frame_b64)
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        await manager.send_message(client_id, {
            "type": "analysis",
            "data": {
                "type": "facial",
                "result": response_data
            }
        })
        
        if session_id:
            session = await session_manager.get_session(session_id)
            if session:
                state = await session_manager.update_facial_state(session_id, result)
                if state:
                    await manager.send_message(client_id, {
                        "type": "state",
                        "data": _serialize_state(state)
                    })
    
    except Exception as e:
        await manager.send_message(client_id, {
            "type": "error",
            "data": {"message": f"帧分析错误: {str(e)}"}
        })


async def _handle_audio_message(client_id: str, session_id: str, data: dict):
    """处理音频消息"""
    try:
        audio_b64 = data.get("audio", "")
        if not audio_b64:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {"message": "缺少音频数据"}
            })
            return
        
        result = voice_emotion_analyzer.analyze_base64_audio(audio_b64)
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        await manager.send_message(client_id, {
            "type": "analysis",
            "data": {
                "type": "voice",
                "result": response_data
            }
        })
        
        if session_id and result.voice_detected:
            session = await session_manager.get_session(session_id)
            if session:
                state = await session_manager.update_voice_state(session_id, result)
                if state:
                    await manager.send_message(client_id, {
                        "type": "state",
                        "data": _serialize_state(state)
                    })
    
    except Exception as e:
        await manager.send_message(client_id, {
            "type": "error",
            "data": {"message": f"音频分析错误: {str(e)}"}
        })


async def _handle_state_request(client_id: str, session_id: str):
    """处理状态请求"""
    if not session_id:
        await manager.send_message(client_id, {
            "type": "error",
            "data": {"message": "未绑定会话"}
        })
        return
    
    state = await session_manager.get_current_state(session_id)
    stats = await session_manager.get_emotion_stats(session_id)
    
    await manager.send_message(client_id, {
        "type": "state",
        "data": {
            "current": _serialize_state(state) if state else None,
            "stats": stats
        }
    })


@router.get("/ws/debug")
async def websocket_debug():
    """WebSocket调试页面（仅用于开发）"""
    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>WebSocket 调试</title>
        <style>
            body { font-family: Arial; max-width: 800px; margin: 20px auto; padding: 20px; }
            #messages { height: 400px; overflow-y: scroll; border: 1px solid #ccc; padding: 10px; margin: 10px 0; }
            .message { margin: 5px 0; padding: 5px; border-radius: 5px; }
            .sent { background: #e3f2fd; }
            .received { background: #f5f5f5; }
            input, button { padding: 8px; margin: 5px 0; }
        </style>
    </head>
    <body>
        <h1>WebSocket 调试</h1>
        <div>
            <button id="connectBtn">连接</button>
            <button id="disconnectBtn" disabled>断开</button>
            <span id="status">未连接</span>
        </div>
        <div id="messages"></div>
        <div>
            <input type="text" id="messageInput" placeholder="输入消息..." style="width: 70%;">
            <button id="sendBtn" disabled>发送</button>
        </div>
        
        <script>
            let ws = null;
            const connectBtn = document.getElementById('connectBtn');
            const disconnectBtn = document.getElementById('disconnectBtn');
            const sendBtn = document.getElementById('sendBtn');
            const statusEl = document.getElementById('status');
            const messagesEl = document.getElementById('messages');
            const inputEl = document.getElementById('messageInput');
            
            const clientId = 'debug_' + Math.random().toString(36).substr(2, 9);
            
            function addMessage(text, isSent) {
                const div = document.createElement('div');
                div.className = 'message ' + (isSent ? 'sent' : 'received');
                div.textContent = text;
                messagesEl.appendChild(div);
                messagesEl.scrollTop = messagesEl.scrollHeight;
            }
            
            connectBtn.onclick = () => {
                const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
                const url = protocol + '//' + window.location.host + '/ws?client_id=' + clientId;
                ws = new WebSocket(url);
                
                ws.onopen = () => {
                    statusEl.textContent = '已连接';
                    connectBtn.disabled = true;
                    disconnectBtn.disabled = false;
                    sendBtn.disabled = false;
                    addMessage('连接成功', false);
                };
                
                ws.onmessage = (event) => {
                    const data = JSON.parse(event.data);
                    addMessage('收到: ' + JSON.stringify(data), false);
                };
                
                ws.onclose = () => {
                    statusEl.textContent = '已断开';
                    connectBtn.disabled = false;
                    disconnectBtn.disabled = true;
                    sendBtn.disabled = true;
                    addMessage('连接已断开', false);
                };
                
                ws.onerror = (error) => {
                    addMessage('错误: ' + error, false);
                };
            };
            
            disconnectBtn.onclick = () => {
                if (ws) ws.close();
            };
            
            sendBtn.onclick = () => {
                const text = inputEl.value;
                if (!text || !ws) return;
                
                try {
                    const message = JSON.parse(text);
                    ws.send(JSON.stringify(message));
                    addMessage('发送: ' + text, true);
                    inputEl.value = '';
                } catch (e) {
                    addMessage('JSON格式错误', false);
                }
            };
            
            inputEl.onkeypress = (e) => {
                if (e.key === 'Enter') sendBtn.onclick();
            };
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html)
