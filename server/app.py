import os
import json
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# --- LLM Configuration --
# This is a dummy key, the real one is now on the client for browser_use
# But the server still needs it for non-browser planning.
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME")

# --- OpenAI Client Initialization ---
try:
    client = OpenAI(
        api_key=OPENAI_API_KEY,
        base_url=OPENAI_BASE_URL,
    )
except Exception as e:
    print(f"Error initializing OpenAI client: {e}")
    client = None

# --- System Prompt for LLM ---
SYSTEM_PROMPT = """You are a helpful and versatile AI agent controller. Your goal is to either create a step-by-step plan to fulfill a user's request using available tools, OR to have a simple conversation.

Your response MUST be a single JSON object.

1.  **For complex web browsing tasks**, respond with a single `browser_use` task. The `objective` should be the user's entire, original request.
    Example for "search for X and find Y":
    ```json
    {
      "response_type": "plan",
      "tasks": [
        { "type": "browser_use", "payload": { "objective": "search for X and find Y" } }
      ]
    }
    ```

2.  **For local file tasks**, respond with a plan of `execute_shell`, `read_file`, `write_file`.

3.  **For conversational messages**, respond with an `answer`.
    ```json
    {
      "response_type": "answer",
      "text": "Your conversational reply here."
    }
    ```

4.  **If you cannot fulfill the request**, respond with an `error`.
    ```json
    {
      "response_type": "error",
      "message": "I am unable to process this request."
    }
    ```
"""

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
socketio = SocketIO(app)

# --- State Management ---
global_plan = []
clients = {}

def get_client_sid():
    return next(iter(clients), None)

def execute_next_task():
    global global_plan
    if not global_plan:
        print("Plan is empty. All tasks executed.")
        socketio.emit('response_to_user', {'data': "✅ 计划已全部执行完毕。"})
        return

    task = global_plan.pop(0)
    client_sid = get_client_sid()
    if client_sid:
        print(f"Executing next task: {task}")
        socketio.emit('task_to_client', task, room=client_sid)
        socketio.emit('response_to_user', {'data': f"下一步: {task.get('type')}..."})
    else:
        socketio.emit('response_to_user', {'data': "错误：没有可用的 Agent Client。"})

@app.route('/')
def index():
    return render_template('index.html')

# --- API for Workspace File Preview ---

@app.route('/api/workspace/files')
def list_workspace_files():
    try:
        workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../workspace'))
        files = [f for f in os.listdir(workspace_dir) if os.path.isfile(os.path.join(workspace_dir, f))]
        return jsonify(files)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/workspace/file')
def get_workspace_file():
    file_path = request.args.get('path')
    if not file_path:
        return jsonify({"error": "File path is required"}), 400
    
    try:
        workspace_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../workspace'))
        safe_path = os.path.join(workspace_dir, file_path)
        if not os.path.abspath(safe_path).startswith(workspace_dir):
            return jsonify({"error": "Access denied"}), 403
        
        with open(safe_path, 'r', encoding='utf-8') as f:
            content = f.read()
        return jsonify({"content": content})
    except FileNotFoundError:
        return jsonify({"error": "File not found"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@socketio.on('register_client')
def handle_register_client(data):
    clients[request.sid] = {'type': 'client'}
    print(f"Agent Client {request.sid} connected.")
    socketio.emit('response_to_user', {'data': 'Agent Client 已连接，随时待命。'})

@socketio.on('message_from_user')
def handle_message_from_user(msg):
    global global_plan # <--- THE CRITICAL FIX
    print(f'Received message from user: {msg}')
    
    if not client:
        socketio.emit('response_to_user', {'data': "错误：OpenAI 客户端未初始化。"})
        return

    try:
        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": msg}
            ],
            temperature=0.1,
            response_format={"type": "json_object"}
        )
        
        response_str = response.choices[0].message.content
        if not response_str:
            raise ValueError("LLM returned an empty response.")

        response_data = json.loads(response_str)
        print(f"LLM generated response: {response_data}")

        response_type = response_data.get('response_type')

        if response_type == 'plan':
            global_plan = response_data.get('tasks', [])
            if not global_plan:
                 socketio.emit('response_to_user', {'data': "我理解您需要我执行任务，但未能制定出具体计划，请您把指令描述得更清晰一些。"})
                 return
            socketio.emit('response_to_user', {'data': f"已生成计划，共 {len(global_plan)} 个步骤。准备开始执行..."})
            execute_next_task()
        elif response_type == 'answer':
            socketio.emit('response_to_user', {'data': response_data.get('text', "...")})
        elif response_type == 'error':
            socketio.emit('response_to_user', {'data': f"错误: {response_data.get('message', '未知错误')}"})
        else:
            raise ValueError(f"LLM returned an unknown response type: {response_type}")

    except Exception as e:
        error_msg = f"处理指令时出错: {e}"
        print(error_msg)
        socketio.emit('response_to_user', {'data': error_msg})

@socketio.on('task_stream_from_client')
def handle_task_stream(stream):
    if 'output' in stream:
        socketio.emit('response_to_user', {'data': stream['output']})

@socketio.on('task_result_from_client')
def handle_task_result(result):
    print(f'Received task result: {result}')
    socketio.emit('response_to_user', {'data': f"结果: {result.get('result', '无结果')}"})
    execute_next_task()

@socketio.on('disconnect')
def handle_disconnect():
    if request.sid in clients:
        del clients[request.sid]
        print(f"Agent Client {request.sid} disconnected.")

if __name__ == '__main__':
    socketio.run(app, debug=True, port=5000, use_reloader=False)
