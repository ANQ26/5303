"""
WebSocket实时通信路由 (增强版)
WebSocket Real-time Communication Routes (Enhanced)

新增功能:
- JWT Token 认证
- 连接限流
- 详细日志
- 输入内容安全校验
- 更清晰的错误信息
"""

import json
import base64
import uuid
from datetime import datetime
from typing import Dict, Set, Optional
from fastapi import (
    APIRouter,
    WebSocket,
    WebSocketDisconnect,
    Depends,
    Query,
    status
)
from fastapi.responses import HTMLResponse
import asyncio

from backend.app.config import settings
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
    session_manager,
    rate_limiter,
    app_logger,
    security_validator,
    auth_service,
    ErrorCode
)

router = APIRouter(tags=["WebSocket"])


def validate_token(token: str) -> Optional[dict]:
    """验证WebSocket连接的Token"""
    try:
        token = token.replace("Bearer ", "").strip()
        user = auth_service.get_user_from_token(token)
        if user:
            return {
                "id": str(user.id),
                "username": user.username,
                "email": user.email,
                "role": user.role.value
            }
        return None
    except Exception as e:
        app_logger.log_warning(f"WebSocket Token验证失败: {str(e)}")
        return None


class ConnectionManager:
    """WebSocket连接管理器"""
    
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.session_mappings: Dict[str, str] = {}
        self.user_mappings: Dict[str, dict] = {}
        self.connection_counts: Dict[str, int] = {}
        self._lock = asyncio.Lock()
    
    async def connect(
        self,
        websocket: WebSocket,
        client_id: str,
        user: Optional[dict] = None
    ) -> bool:
        """接受连接"""
        await websocket.accept()
        async with self._lock:
            self.active_connections[client_id] = websocket
            if user:
                self.user_mappings[client_id] = user
                user_id = user["id"]
                self.connection_counts[user_id] = self.connection_counts.get(user_id, 0) + 1
        return True
    
    async def disconnect(self, client_id: str):
        """断开连接"""
        async with self._lock:
            if client_id in self.active_connections:
                del self.active_connections[client_id]
            if client_id in self.session_mappings:
                del self.session_mappings[client_id]
            if client_id in self.user_mappings:
                user_id = self.user_mappings[client_id]["id"]
                if user_id in self.connection_counts:
                    self.connection_counts[user_id] -= 1
                    if self.connection_counts[user_id] <= 0:
                        del self.connection_counts[user_id]
                del self.user_mappings[client_id]
    
    async def bind_session(self, client_id: str, session_id: str):
        """绑定客户端到会话"""
        async with self._lock:
            self.session_mappings[client_id] = session_id
    
    async def get_session_id(self, client_id: str) -> Optional[str]:
        """获取客户端绑定的会话ID"""
        async with self._lock:
            return self.session_mappings.get(client_id)
    
    async def get_user(self, client_id: str) -> Optional[dict]:
        """获取客户端关联的用户信息"""
        async with self._lock:
            return self.user_mappings.get(client_id)
    
    async def get_connection_count(self, user_id: str) -> int:
        """获取用户的连接数"""
        async with self._lock:
            return self.connection_counts.get(user_id, 0)
    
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

MAX_CONNECTIONS_PER_USER = 10
MAX_FRAME_SIZE_MB = 5
MAX_AUDIO_SIZE_MB = 10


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
    client_id: str = Query(..., description="客户端ID"),
    session_id: Optional[str] = Query(None, description="会话ID"),
    token: Optional[str] = Query(None, description="JWT认证Token")
):
    """
    WebSocket实时通信端点
    
    权限: 需要JWT认证
    限流: 单用户最多10个连接
    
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
    request_id = str(uuid.uuid4())
    
    user = None
    if token:
        user = validate_token(token)
    
    if not user:
        await websocket.accept()
        await websocket.send_json({
            "type": "error",
            "data": {
                "code": ErrorCode.AUTHENTICATION_FAILED.code,
                "message": "认证失败：无效的Token",
                "request_id": request_id
            }
        })
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        app_logger.log_warning(
            "WebSocket连接被拒绝：无效Token",
            {"client_id": client_id, "request_id": request_id}
        )
        return
    
    connection_count = await manager.get_connection_count(user["id"])
    if connection_count >= MAX_CONNECTIONS_PER_USER:
        await websocket.accept()
        await websocket.send_json({
            "type": "error",
            "data": {
                "code": ErrorCode.RATE_LIMIT_EXCEEDED.code,
                "message": f"连接数超出限制，最多允许 {MAX_CONNECTIONS_PER_USER} 个连接",
                "request_id": request_id
            }
        })
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        app_logger.log_warning(
            f"WebSocket连接被拒绝：连接数超出限制 ({connection_count}/{MAX_CONNECTIONS_PER_USER})",
            {"user_id": user["id"], "username": user["username"], "request_id": request_id}
        )
        return
    
    await manager.connect(websocket, client_id, user)
    
    app_logger.log_info(
        f"用户 {user['username']} WebSocket连接成功",
        {
            "client_id": client_id,
            "user_id": user["id"],
            "request_id": request_id,
            "connection_count": connection_count + 1
        }
    )
    
    try:
        if session_id:
            await manager.bind_session(client_id, session_id)
        else:
            session_id = await session_manager.create_session(user["id"])
            await manager.bind_session(client_id, session_id)
        
        await manager.send_message(client_id, {
            "type": "connected",
            "data": {
                "client_id": client_id,
                "session_id": session_id,
                "user": {
                    "id": user["id"],
                    "username": user["username"],
                    "role": user["role"]
                },
                "timestamp": datetime.now().isoformat(),
                "request_id": request_id
            }
        })
        
        while True:
            try:
                ping_interval = getattr(settings, 'WEBSOCKET_PING_INTERVAL', 30)
                data = await asyncio.wait_for(
                    websocket.receive_json(),
                    timeout=ping_interval
                )
            except asyncio.TimeoutError:
                await manager.send_message(client_id, {
                    "type": "ping",
                    "data": {
                        "timestamp": datetime.now().isoformat(),
                        "request_id": str(uuid.uuid4())
                    }
                })
                continue
            
            message_type = data.get("type", "unknown")
            message_data = data.get("data", {})
            
            if message_type == "ping":
                await manager.send_message(client_id, {
                    "type": "pong",
                    "data": {
                        "timestamp": datetime.now().isoformat(),
                        "request_id": str(uuid.uuid4())
                    }
                })
            
            elif message_type == "frame":
                await _handle_frame_message(client_id, session_id, message_data, user)
            
            elif message_type == "audio":
                await _handle_audio_message(client_id, session_id, message_data, user)
            
            elif message_type == "state":
                await _handle_state_request(client_id, session_id, user)
            
            elif message_type == "bind_session":
                new_session_id = message_data.get("session_id")
                if new_session_id:
                    session = await session_manager.get_session(new_session_id)
                    if session:
                        await manager.bind_session(client_id, new_session_id)
                        session_id = new_session_id
                        await manager.send_message(client_id, {
                            "type": "session_bound",
                            "data": {
                                "session_id": session_id,
                                "request_id": str(uuid.uuid4())
                            }
                        })
                    else:
                        await manager.send_message(client_id, {
                            "type": "error",
                            "data": {
                                "code": ErrorCode.SESSION_NOT_FOUND.code,
                                "message": "会话不存在或已过期",
                                "request_id": str(uuid.uuid4())
                            }
                        })
            
            else:
                await manager.send_message(client_id, {
                    "type": "error",
                    "data": {
                        "code": ErrorCode.INVALID_INPUT.code,
                        "message": f"未知的消息类型: {message_type}",
                        "request_id": str(uuid.uuid4())
                    }
                })
    
    except WebSocketDisconnect:
        app_logger.log_info(
            f"用户 {user['username']} WebSocket断开连接",
            {"client_id": client_id, "user_id": user["id"]}
        )
        await manager.disconnect(client_id)
    
    except Exception as e:
        app_logger.log_error(
            ErrorCode.WEBSOCKET_ERROR,
            f"WebSocket错误: {str(e)}",
            {"client_id": client_id, "user_id": user["id"]},
            exception=e
        )
        try:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.WEBSOCKET_ERROR.code,
                    "message": "连接错误",
                    "request_id": request_id
                }
            })
        except:
            pass
        await manager.disconnect(client_id)


async def _handle_frame_message(
    client_id: str,
    session_id: str,
    data: dict,
    user: dict
):
    """处理图像帧消息"""
    req_id = str(uuid.uuid4())
    try:
        frame_b64 = data.get("frame", "")
        if not frame_b64:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.INVALID_INPUT.code,
                    "message": "缺少图像帧数据",
                    "request_id": req_id
                }
            })
            return
        
        try:
            frame_bytes = base64.b64decode(frame_b64)
        except Exception as e:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.INVALID_INPUT.code,
                    "message": "图像格式错误",
                    "request_id": req_id
                }
            })
            return
        
        size_result = security_validator.validate_file_size(
            len(frame_bytes),
            max_size_mb=MAX_FRAME_SIZE_MB
        )
        if not size_result.valid:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.FILE_TOO_LARGE.code,
                    "message": f"图像过大，最大允许 {MAX_FRAME_SIZE_MB}MB",
                    "request_id": req_id
                }
            })
            return
        
        allowed, limit_info = rate_limiter.check_user_rate_limit(
            user["id"],
            "user_heavy"
        )
        if not allowed:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.RATE_LIMIT_EXCEEDED.code,
                    "message": "请求过于频繁，请稍后再试",
                    "request_id": req_id,
                    "limit_info": limit_info
                }
            })
            return
        
        result = expression_analyzer.analyze_frame(frame_bytes)
        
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
                "result": response_data,
                "request_id": req_id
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
        app_logger.log_warning(
            f"帧分析错误: {str(e)}",
            {"client_id": client_id, "user_id": user["id"]}
        )
        await manager.send_message(client_id, {
            "type": "error",
            "data": {
                "code": ErrorCode.FACE_ANALYSIS_ERROR.code,
                "message": "帧分析错误",
                "request_id": req_id
            }
        })


async def _handle_audio_message(
    client_id: str,
    session_id: str,
    data: dict,
    user: dict
):
    """处理音频消息"""
    req_id = str(uuid.uuid4())
    try:
        audio_b64 = data.get("audio", "")
        if not audio_b64:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.INVALID_INPUT.code,
                    "message": "缺少音频数据",
                    "request_id": req_id
                }
            })
            return
        
        try:
            audio_bytes = base64.b64decode(audio_b64)
        except Exception as e:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.INVALID_INPUT.code,
                    "message": "音频格式错误",
                    "request_id": req_id
                }
            })
            return
        
        size_result = security_validator.validate_file_size(
            len(audio_bytes),
            max_size_mb=MAX_AUDIO_SIZE_MB
        )
        if not size_result.valid:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.FILE_TOO_LARGE.code,
                    "message": f"音频过大，最大允许 {MAX_AUDIO_SIZE_MB}MB",
                    "request_id": req_id
                }
            })
            return
        
        allowed, limit_info = rate_limiter.check_user_rate_limit(
            user["id"],
            "user_heavy"
        )
        if not allowed:
            await manager.send_message(client_id, {
                "type": "error",
                "data": {
                    "code": ErrorCode.RATE_LIMIT_EXCEEDED.code,
                    "message": "请求过于频繁，请稍后再试",
                    "request_id": req_id
                }
            })
            return
        
        result = voice_emotion_analyzer.analyze_audio(audio_bytes)
        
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
                "result": response_data,
                "request_id": req_id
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
        app_logger.log_warning(
            f"音频分析错误: {str(e)}",
            {"client_id": client_id, "user_id": user["id"]}
        )
        await manager.send_message(client_id, {
            "type": "error",
            "data": {
                "code": ErrorCode.VOICE_ANALYSIS_ERROR.code,
                "message": "音频分析错误",
                "request_id": req_id
            }
        })


async def _handle_state_request(client_id: str, session_id: str, user: dict):
    """处理状态请求"""
    req_id = str(uuid.uuid4())
    if not session_id:
        await manager.send_message(client_id, {
            "type": "error",
            "data": {
                "code": ErrorCode.SESSION_NOT_FOUND.code,
                "message": "未绑定会话",
                "request_id": req_id
            }
        })
        return
    
    session = await session_manager.get_session(session_id)
    if not session:
        await manager.send_message(client_id, {
            "type": "error",
            "data": {
                "code": ErrorCode.SESSION_NOT_FOUND.code,
                "message": "会话不存在或已过期",
                "request_id": req_id
            }
        })
        return
    
    state = await session_manager.get_current_state(session_id)
    stats = await session_manager.get_emotion_stats(session_id)
    
    await manager.send_message(client_id, {
        "type": "state",
        "data": {
            "current": _serialize_state(state) if state else None,
            "stats": stats,
            "request_id": req_id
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
            .error { color: #d32f2f; font-weight: bold; }
        </style>
    </head>
    <body>
        <h1>WebSocket 调试</h1>
        <div>
            <label>Token: </label>
            <input type="text" id="tokenInput" placeholder="输入JWT Token" style="width: 70%;">
        </div>
        <div>
            <button id="connectBtn">连接</button>
            <button id="disconnectBtn" disabled>断开</button>
            <span id="status">未连接</span>
        </div>
        <div id="messages"></div>
        <div>
            <input type="text" id="messageInput" placeholder="输入消息 (JSON格式)..." style="width: 70%;">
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
            const tokenInput = document.getElementById('tokenInput');
            
            const clientId = 'debug_' + Math.random().toString(36).substr(2, 9);
            
            function addMessage(text, isSent, isError) {
                const div = document.createElement('div');
                div.className = 'message ' + (isSent ? 'sent' : 'received') + (isError ? ' error' : '');
                div.textContent = text;
                messagesEl.appendChild(div);
                messagesEl.scrollTop = messagesEl.scrollHeight;
            }
            
            connectBtn.onclick = () => {
                const token = tokenInput.value;
                if (!token) {
                    addMessage('请输入Token', false, true);
                    return;
                }
                
                const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
                let url = protocol + '//' + window.location.host + '/ws?client_id=' + clientId;
                if (token) {
                    url += '&token=' + encodeURIComponent(token);
                }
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
                    addMessage('收到: ' + JSON.stringify(data), false, data.type === 'error');
                };
                
                ws.onclose = (event) => {
                    statusEl.textContent = '已断开 (code: ' + event.code + ')';
                    connectBtn.disabled = false;
                    disconnectBtn.disabled = true;
                    sendBtn.disabled = true;
                    addMessage('连接已断开 (code: ' + event.code + ')', false, true);
                };
                
                ws.onerror = (error) => {
                    addMessage('错误: ' + error, false, true);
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
                    addMessage('JSON格式错误', false, true);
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
