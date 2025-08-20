import os
import requests
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# The API key is loaded from the environment variables
API_KEY = os.getenv("API_KEY")
API_URL = "http://api.resytech.com/text-model"

async def get_text_response(prompt: str) -> str:
    """
    Sends a prompt to the text generation model and returns the response.

    Args:
        prompt: The text prompt from the user.

    Returns:
        The generated text response.
    """
    try:
        payload = {"prompt": prompt}
        headers = {"Authorization": f"Bearer {API_KEY}"}
        
        # Make a POST request to the text generation API
        response = requests.post(API_URL, json=payload, headers=headers)
        response.raise_for_status()  # Raise an exception for bad status codes
        
        return response.json().get("response", "No response received.")
    
    except requests.exceptions.RequestException as e:
        print(f"Error fetching text response: {e}")
        return f"An error occurred while getting the text response: {e}"

