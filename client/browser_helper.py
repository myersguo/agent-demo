import sys
import os
import asyncio
from browser_use import Agent, ChatOpenAI
from dotenv import load_dotenv

# Load environment variables from a .env file
dotenv_path = os.path.join(os.path.dirname(__file__), '.env')
load_dotenv(dotenv_path=dotenv_path)

# --- LLM Configuration ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME") or "gpt-3.5-turbo"

async def main():
    if len(sys.argv) < 2:
        print("Usage: python browser_helper.py <objective>")
        sys.exit(1)

    task = sys.argv[1]
    
    try:
        print(f"Browser Helper: Starting Agent for task - '{task}'", flush=True)
        
        llm = ChatOpenAI(
            model=MODEL_NAME,
            api_key=OPENAI_API_KEY,
            base_url=OPENAI_BASE_URL
        )

        agent = Agent(
            task=task,
            llm=llm,
            headless=True,
            disable_extension=True
        )
        # Correctly await the async run method
        await agent.run()

        print("\nBrowser Helper: Task finished.")

    except Exception as e:
        print(f"Browser Helper Error: {e}")
        #traceback
        import traceback
        print(traceback.format_exc())
        sys.exit(1)

if __name__ == "__main__":
    # Run the async main function
    asyncio.run(main())
