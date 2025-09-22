import socketio
import os
import subprocess
import httpx
import time
from bs4 import BeautifulSoup
import traceback
# import browser_use # Defer this import

sio = socketio.Client()

# --- Task Handlers ---

def handle_shell_task(payload):
    command = payload.get('command')
    process = subprocess.Popen(
        command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, 
        text=True, encoding='utf-8', errors='replace', cwd='../workspace'
    )
    for line in iter(process.stdout.readline, ''):
        if line:
            print(line.strip())
            sio.emit('task_stream_from_client', {'output': line.strip()})
    process.stdout.close()
    return_code = process.wait()
    sio.emit('task_result_from_client', {'result': f"命令执行完毕，退出码: {return_code}"})

def handle_read_file_task(payload):
    path = payload.get('path') or payload.get('filename')
    safe_path = get_safe_path(path)
    with open(safe_path, 'r', encoding='utf-8') as f:
        content = f.read()
    sio.emit('task_result_from_client', {'result': f"文件读取成功:\n{content}"})

def handle_write_file_task(payload):
    path = payload.get('path') or payload.get('filename') or payload.get('file_path')
    content = payload.get('content')
    safe_path = get_safe_path(path)
    os.makedirs(os.path.dirname(safe_path), exist_ok=True)
    with open(safe_path, 'w', encoding='utf-8') as f:
        f.write(content)
    with open(safe_path, 'r', encoding='utf-8') as f:
        read_content = f.read()
    sio.emit('task_result_from_client', {'result': f"文件写入成功: {path}. 内容:\n{read_content}"})
    time.sleep(1)


def handle_browser_task(payload):
    objective = payload.get('objective')
    sio.emit('task_stream_from_client', {'output': f'正在通过代理脚本启动浏览器任务: "{objective}"'}) 
    
    # Use the helper script with Popen to stream stdout
    # We need to escape quotes in the objective for the shell
    escaped_objective = objective.replace('"', '\"' )
    command = f'python client/browser_helper.py "{escaped_objective}"'
    
    process = subprocess.Popen(
        command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, 
        text=True, encoding='utf-8', errors='replace', cwd='../' 
    )
    
    for line in iter(process.stdout.readline, ''):
        if line:
            sio.emit('task_stream_from_client', {'output': line.strip()})
            
    process.stdout.close()
    return_code = process.wait()
    sio.emit('task_result_from_client', {'result': f"浏览器代理脚本执行完毕，退出码: {return_code}"})

# --- Socket.IO Event Handlers ---

@sio.event
def connect():
    print('成功连接到服务器')
    sio.emit('register_client', {'data': 'I am an agent client'})

@sio.event
def disconnect():
    print('与服务器断开连接')

@sio.on('task_to_client')
def on_task(data):
    print(f'收到任务: {data}')
    task_type = data.get('type')
    payload = data.get('payload')
    
    try:
        if task_type == 'execute_shell':
            handle_shell_task(payload)
        elif task_type == 'read_file':
            handle_read_file_task(payload)
        elif task_type == 'write_file':
            handle_write_file_task(payload)
        elif task_type == 'browser_use':
            handle_browser_task(payload)
        else:
            sio.emit('task_result_from_client', {'result': f"未知任务类型: {task_type}"})

    except Exception as e:
        error_type = type(e).__name__
        error_message = str(e)
        stack_trace = traceback.format_exc()
        
        error_payload = {
            'status': 'error',
            'error_type': error_type,
            'error_message': error_message,
            'traceback': stack_trace
        }
        
        result = f"客户端任务执行出错: {error_message}"
        print(result)
        print(stack_trace)
        sio.emit('task_result_from_client', {'result': error_payload})

def get_safe_path(path):
    # Prepend 'workspace' to the path to ensure it's always within the workspace
    workspace_path = os.path.abspath(os.path.join('../', 'workspace'))
    safe_path = os.path.abspath(os.path.join(workspace_path, path))
    
    # Final check to ensure the path is within the workspace
    if not safe_path.startswith(workspace_path):
        raise PermissionError("不允许访问工作区之外的路径")
    return safe_path

if __name__ == '__main__':
    try:
        sio.connect('http://localhost:5000')
        sio.wait()
    except socketio.exceptions.ConnectionError as e:
        print(f"连接失败: {e}")
    finally:
        if sio.connected:
            sio.disconnect()
