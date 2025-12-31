from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room, leave_room
from datetime import datetime, timezone, timedelta

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
# 加入 async_mode='threading'
socketio = SocketIO(app, cors_allowed_origins="*")

# --- 資料儲存 (記憶體暫存，重啟會消失) ---
# users: 儲存 { sid: nickname }
users = {}
# rooms: 儲存 { room_name: [nickname1, nickname2, ...] }
rooms_data = {}

# --- 工具函式：取得台灣時間 ---
def get_tw_time():
    tz = timezone(timedelta(hours=8))  # UTC+8
    now = datetime.now(tz)
    return now.strftime('%H:%M')  # 回傳格式如 14:30

@app.route('/')
def index():
    return render_template('index.html')

# --- SocketIO 事件處理 ---

# 1. 使用者連線
@socketio.on('connect')
def handle_connect():
    print(f'Client connected: {request.sid}')

# 2. 設定暱稱 (簡化版登入)
@socketio.on('set_nickname')
def handle_set_nickname(nickname):
    # 檢查暱稱是否重複
    if nickname in users.values():
        emit('error_msg', '這個暱稱有人用了，換一個吧！')
    else:
        users[request.sid] = nickname
        emit('login_success', nickname)
        print(f'{nickname} 登入成功')

# 3. 加入/創建房間
@socketio.on('join_room_event')
def handle_join_room(room_name):
    nickname = users.get(request.sid)
    if not nickname: return

    join_room(room_name)
    
    # 初始化房間名單
    if room_name not in rooms_data:
        rooms_data[room_name] = []
    
    if nickname not in rooms_data[room_name]:
        rooms_data[room_name].append(nickname)

    # 通知自己
    emit('room_joined', room_name)
    
    # 廣播系統訊息：某人加入
    emit('system_msg', {
        'room': room_name,
        'text': f'{nickname} 進入了聊天室',
        'time': get_tw_time()
    }, to=room_name)

    # 更新成員列表
    emit('update_members', {
        'room': room_name,
        'members': rooms_data[room_name]
    }, to=room_name)

# 4. 傳送訊息
@socketio.on('chat_message')
def handle_message(data):
    room = data['room']
    msg = data['msg']
    nickname = users.get(request.sid)
    
    if nickname and room:
        emit('chat_message', {
            'room': room,
            'user': nickname,
            'text': msg,
            'time': get_tw_time()
        }, to=room)

# 5. 踢人功能
@socketio.on('kick_user')
def handle_kick(data):
    kicker = users.get(request.sid)
    target_name = data['target']
    room = data['room']

    # 找出被踢的人的 SID
    target_sid = None
    for sid, name in users.items():
        if name == target_name:
            target_sid = sid
            break
    
    if target_sid:
        # 1. 強制讓目標離開 socket room
        leave_room(room, sid=target_sid)
        
        # 2. 從房間名單移除
        if room in rooms_data and target_name in rooms_data[room]:
            rooms_data[room].remove(target_name)

        # 3. 通知被踢的人 (讓他前端切換畫面)
        emit('kicked', room, room=target_sid)

        # 4. 廣播通知大家
        emit('system_msg', {
            'room': room,
            'text': f'⚠️ {target_name} 被 {kicker} 踢出去了！',
            'time': get_tw_time()
        }, to=room)

        # 5. 更新成員列表
        emit('update_members', {
            'room': room,
            'members': rooms_data[room]
        }, to=room)

# 6. 邀請功能
@socketio.on('invite_user')
def handle_invite(data):
    sender = users.get(request.sid)
    target_name = data['target']
    room = data['room']

    # 找目標 SID
    target_sid = None
    for sid, name in users.items():
        if name == target_name:
            target_sid = sid
            break
    
    if target_sid:
        # 發送私訊邀請
        emit('invite_received', {
            'from': sender,
            'room': room
        }, room=target_sid)
        
        # 回報邀請者
        emit('system_msg', {
            'room': room,
            'text': f'已送出邀請給 {target_name}',
            'time': get_tw_time()
        }) # 只回傳給自己看
    else:
        emit('error_msg', f'找不到 {target_name}，請確認他在線上')

# 斷線處理
@socketio.on('disconnect')
def handle_disconnect():
    nickname = users.get(request.sid)
    if nickname:
        # 從所有房間移除該使用者
        for room_name, members in rooms_data.items():
            if nickname in members:
                members.remove(nickname)
                emit('update_members', {'room': room_name, 'members': members}, to=room_name)
        
        del users[request.sid]
        print(f'{nickname} 斷線了')

if __name__ == '__main__':
    # host='0.0.0.0' 讓同網域的其他電腦也能連
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)