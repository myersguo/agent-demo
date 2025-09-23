import os
import json
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit
from openai import OpenAI
from dotenv import load_dotenv
from tavily import TavilyClient
import requests
from bs4 import BeautifulSoup, SoupStrainer

load_dotenv()

# --- LLM Configuration --
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

# --- API Key Debugging ---
print("-"*50)
print(f"Attempting to load TAVILY_API_KEY...")
if TAVILY_API_KEY:
    print("✅ TAVILY_API_KEY loaded successfully.")
else:
    print("❌ WARNING: TAVILY_API_KEY not found.")
    print("    Please ensure it is set in a .env file in the project root.")
print("-"*50)

# --- Client Initializations ---
try:
    client = OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
    tavily = TavilyClient(api_key=TAVILY_API_KEY)
except Exception as e:
    print(f"Error initializing clients: {e}")
    client = None
    tavily = None

# --- Constants ---
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
WORKSPACE_DIR = os.path.join(PROJECT_ROOT, 'workspace')

# --- System Prompt for LLM ---
SYSTEM_PROMPT = """You are an autonomous agent. Your goal is to fulfill the user's request by breaking it down into a series of steps and executing them using the available tools.

**1. Thought Process:**
First, think about the user's request. Understand the goal. Create a plan as a list of steps. You will be given the user's request, the conversation history, and the history of previous actions. As you complete steps, you can update the plan.

**2. Your Response:**
You MUST respond with a single JSON object with three keys: "thought", "plan", and "task".
- "thought": A string explaining your reasoning.
- "plan": A list of strings representing the steps to be taken.
- "task": A JSON object representing the *next* task to execute from your plan.

**3. Available Tools:**
The `task` object must have a `type` and a `payload`. The available types are:

- `tavily_search`: For web searches.
  - `payload`: { "query": "your search query" }
- `browse_url`: To get the content of a URL. The content will be added to your context for the next step. It will NOT be shown to the user directly.
  - `payload`: { "url": "the url to browse" }
- `execute_shell`, `read_file`, `write_file`: For local file operations. These tasks are sent to a client application. When a plan step involves a file operation, the plan step text should include the file path in the format `[file:PATH]`.
  - `payload`: (Depends on the task)
- `finish`: When you have the final answer for the user.
  - `payload`: { "answer": "your final answer" }

**Example:**

User Request: "Research the capital of France and then write a short summary to a file named 'france.txt'."

Your response:
```json
{
  "thought": "The user wants to know the capital of France and save it to a file. I need to first search for the capital, then write it to a file.",
  "plan": [
    "Search for the capital of France.",
    "Write the result to a file named 'france.txt'.",
    "Inform the user that the task is complete."
  ],
  "task": {
    "type": "tavily_search",
    "payload": { "query": "capital of France" }
  }
}
```

After I execute the task, I will call you again with the result. The next call will include the history. You should update your plan if necessary and provide the next task.

**Example with History:**

User Request: "Research the capital of France and then write a short summary to a file named 'france.txt'."
History:
- Task: `tavily_search` with query "capital of France"
- Result: "The capital of France is Paris."

Your next response:
```json
{
  "thought": "I have found the capital of France. Now I need to write this information to the file 'france.txt' as planned.",
  "plan": [
    "Search for the capital of France. (Done)",
    "Write the result to a file named 'france.txt'.",
    "Inform the user that the task is complete."
  ],
  "task": {
    "type": "write_file",
    "payload": { "path": "france.txt", "content": "The capital of France is Paris." }
  }
}
```
"""

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
socketio = SocketIO(app)

# --- State Management ---
sessions = {}
active_tasks = {} # Maps agent client SIDs to user SIDs

def get_session(sid):
    """Gets or creates a session for a given SID."""
    if sid not in sessions:
        sessions[sid] = {
            "history": [],
            "conversation": [],
            "user_message": "",
            "plan": []
        }
    return sessions[sid]
clients = {}

def get_client_sid():
    return next(iter(clients), None)

def tavily_search(query: str):
    """
    Uses the Tavily API to perform a web search.
    """
    if not tavily:
        return "Tavily client is not initialized."
    try:
        response = tavily.search(query=query, search_depth="basic")
        results = response.get('results', [])[:3]
        formatted_results = "\n\n".join([f"Title: {r.get('title')}\nURL: {r.get('url')}\nContent: {r.get('content')}" for r in results])
        return f"Search results:\n{formatted_results}"
    except Exception as e:
        return f"Tavily search failed: {e}"

def browse_url(url: str):
    """
    Uses requests and BeautifulSoup to browse a URL and return its text content.
    """
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Remove script and style elements
        for script_or_style in soup(['script', 'style']):
            script_or_style.decompose()
            
        text = soup.get_text()
        
        # Clean up whitespace
        lines = (line.strip() for line in text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        text = '\n'.join(chunk for chunk in chunks if chunk)
        
        return text[:4000]  # Limit overall size
    except Exception as e:
        return f"URL browsing failed: {e}"

def run_agent(sid, task_result=None):
    session = get_session(sid)

    # Limit conversation history to the last 10 messages
    if "conversation" in session and len(session["conversation"]) > 10:
        session["conversation"] = session["conversation"][-10:]

    if task_result:
        # Limit history to last 5 entries to prevent context overflow
        session["history"].append(task_result)
        if len(session["history"]) > 5:
            session["history"] = session["history"][-5:]

    if not client:
        socketio.emit('response_to_user', {'data': "Error: OpenAI client not initialized."}, room=sid)
        return

    try:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]
        messages.extend(session.get("conversation", []))

        if session["history"]:
            history_str = "\n".join([f"- Task: {h['task']}\n- Result: {str(h['result'])[:500] + '...' if len(str(h['result'])) > 500 else h['result']}" for h in session["history"]])
            messages.append({"role": "user", "content": f"History of previous actions:\n{history_str}"})

        response = client.chat.completions.create(
            model=MODEL_NAME,
            messages=messages,
            temperature=0.1,
            response_format={"type": "json_object"}
        )

        response_str = response.choices[0].message.content
        if not response_str:
            raise ValueError("LLM returned an empty response.")

        # Add robust JSON parsing
        try:
            response_data = json.loads(response_str)
        except json.JSONDecodeError as e:
            error_message = f"Failed to parse LLM response as JSON: {str(e)}\nResponse: {response_str[:200]}..."
            run_agent(sid, task_result={"task": {"type": "error", "payload": {}}, "result": error_message})
            return

        print(f"LLM generated response: {response_data}")

        plan = response_data.get("plan")
        if plan and plan != session.get("plan"):
            session["plan"] = plan
            print(f"LLM generated plan: {plan}")
            socketio.emit('plan_updated', {'plan': plan}, room=sid)

        thought = response_data.get("thought")
        task = response_data.get("task")

        if thought:
            socketio.emit('response_to_user', {'data': f"Thinking: {thought}"}, room=sid)
            session['conversation'].append({'role': 'assistant', 'content': thought})

        if not task:
            socketio.emit('response_to_user', {'data': "Agent did not provide a task."}, room=sid)
            return

        task_type = task.get("type")
        payload = task.get("payload", {})
        
        socketio.emit('response_to_user', {'data': f"Next step: {task_type}..."}, room=sid)

        if task_type == "tavily_search":
            query = payload.get("query")
            if not query:
                run_agent(sid, task_result={"task": task, "result": "Error: Tavily search is missing the query parameter."})
                return
            result = tavily_search(query)
            run_agent(sid, task_result={"task": task, "result": result})
        elif task_type == "browse_url":
            url = payload.get("url")
            if not url:
                run_agent(sid, task_result={"task": task, "result": "Error: browse_url is missing the url parameter."})
                return
            result = browse_url(url)
            run_agent(sid, task_result={"task": task, "result": result})
        elif task_type == "finish":
            answer = payload.get("answer", "Done.")
            socketio.emit('response_to_user', {'data': f"✅ {answer}"}, room=sid)
            session['conversation'].append({'role': 'assistant', 'content': answer})
        else:
            # For file operations, ensure paths are within the workspace
            if task_type in ["read_file", "write_file"]:
                file_path = payload.get("path")
                if not file_path:
                    run_agent(sid, task_result={"task": task, "result": f"Error: {task_type} is missing the path parameter."})
                    return

                # Prepend workspace dir and normalize
                abs_path = os.path.abspath(os.path.join(WORKSPACE_DIR, file_path))

                # Security check: ensure the path is within the workspace
                if not abs_path.startswith(WORKSPACE_DIR):
                    error_msg = f"Error: Access denied. Attempted to access file outside of workspace: {file_path}"
                    run_agent(sid, task_result={"task": task, "result": error_msg})
                    return
                
                # Update payload with the secure, absolute path
                task["payload"]["path"] = abs_path
            
            client_sid = get_client_sid()
            if not client_sid:
                error_msg = "Error: No available Agent Client. Please ensure client is connected."
                socketio.emit('response_to_user', {'data': error_msg}, room=sid)
                run_agent(sid, task_result={"task": task, "result": error_msg})
                return
            
            active_tasks[client_sid] = sid
            socketio.emit('task_to_client', task, room=client_sid)

    except Exception as e:
        error_msg = f"Error processing instruction: {e}"
        print(error_msg)
        socketio.emit('response_to_user', {'data': error_msg}, room=sid)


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
    socketio.emit('response_to_user', {'data': 'Agent Client is connected and ready.'})

@socketio.on('message_from_user')
def handle_message_from_user(msg):
    sid = request.sid
    session = get_session(sid)
    
    # Preserve conversation history, clear the rest for the new message
    conversation = session.get('conversation', [])
    conversation.append({'role': 'user', 'content': msg})

    # Reset session state for new message, but keep conversation
    sessions[sid] = {
        'history': [],
        'user_message': msg,
        'plan': [],
        'conversation': conversation
    }
    print(f'Received message from user {sid}: {msg}')
    run_agent(sid)

@socketio.on('task_stream_from_client')
def handle_task_stream(stream):
    if 'output' in stream:
        socketio.emit('response_to_user', {'data': stream['output']})

@socketio.on('task_result_from_client')
def handle_task_result(result):
    client_sid = request.sid
    user_sid = active_tasks.pop(client_sid, None)
    if not user_sid:
        print(f"Warning: Received task result from client {client_sid} but no associated user session.")
        return

    print(f'Received task result for user {user_sid}: {result}')
    task_result = {"task": result.get('task'), "result": result.get('result', 'No result')}
    run_agent(user_sid, task_result=task_result)

@socketio.on('disconnect')
def handle_disconnect():
    if request.sid in clients:
        del clients[request.sid]
        print(f"Agent Client {request.sid} disconnected.")
        socketio.emit('response_to_user', {'data': f"⚠️ Agent Client disconnected unexpectedly."})

if __name__ == '__main__':
    socketio.run(app, debug=True, port=5000, use_reloader=False)
