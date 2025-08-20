import os
import io
import json
import base64
from flask import Flask, request, jsonify
from flask_cors import CORS
import google.generativeai as genai
from PIL import Image
import docx
import pypdf
import openpyxl
import pandas as pd
import chromadb
from chromadb.utils.embedding_functions import EmbeddingFunction
from langchain_text_splitters import RecursiveCharacterTextSplitter
import logging

# Configure logging for better visibility of what's happening
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Initialize the Flask application
app = Flask(__name__)
# This is critical for allowing the web app to connect to the server
CORS(app) 

# Configure the Generative AI API client.
# You can set your API key in the environment variables.
try:
    genai.configure(api_key=os.environ.get("GENAI_API_KEY"))
    logging.info("Gemini API configured successfully.")
except Exception as e:
    logging.error(f"Failed to configure Gemini API: {e}")
    
MODEL_NAME = os.environ.get("MODEL_NAME", "gemini-1.5-flash")

# Initialize the models
try:
    text_model = genai.GenerativeModel(MODEL_NAME)
    vision_model = genai.GenerativeModel(MODEL_NAME) # Using a more capable vision model
    logging.info("Generative models initialized successfully.")
except Exception as e:
    logging.error(f"Failed to initialize models: {e}")

# Initialize a global in-memory ChromaDB client
# This client and its collection will persist as long as the Flask app is running.
client = chromadb.Client()
collection = None

# A custom embedding function to use the Google GenAI embedding model
class GenAIEmbeddingFunction(EmbeddingFunction):
    """A custom EmbeddingFunction using Google's text-embedding-004 model."""
    def __call__(self, texts):
        model = 'models/text-embedding-004'
        embeddings = genai.embed_content(
            model=model,
            content=texts,
            task_type="RETRIEVAL_DOCUMENT"
        )['embedding']
        return [list(e) for e in embeddings]

def get_document_text(file_stream, file_ext):
    """Parses text from various document types."""
    text = ""
    if file_ext == '.txt':
        text = file_stream.read().decode('utf-8')
    elif file_ext == '.docx':
        doc = docx.Document(io.BytesIO(file_stream.read()))
        text = "\n".join([p.text for p in doc.paragraphs])
    elif file_ext == '.pdf':
        reader = pypdf.PdfReader(file_stream)
        for page in reader.pages:
            text += page.extract_text() or ""
    elif file_ext in ['.xlsx', '.xls']:
        workbook = openpyxl.load_workbook(file_stream)
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            for row in sheet.iter_rows():
                text += " ".join([str(cell.value) for cell in row if cell.value is not None]) + "\n"
    elif file_ext == '.csv':
        df = pd.read_csv(file_stream)
        text = df.to_string()
    return text

@app.route('/health', methods=['GET'])
def index():
    """A simple health check endpoint."""
    return "The Flask server is running!"

@app.route('/api/get-text-response', methods=['POST'])
def get_text_response():
    """Endpoint for the text-only model."""
    try:
        data = request.json
        prompt = data.get('prompt')
        if not prompt:
            return jsonify({"error": "No prompt provided"}), 400

        logging.info(f"Received text prompt: {prompt}")

        response = text_model.generate_content(prompt)
        return jsonify({"response": response.text})

    except Exception as e:
        logging.error(f"Error in get_text_response: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/get-vision-response', methods=['POST'])
def get_vision_response():
    """Endpoint for the vision model."""
    try:
        if 'image' not in request.files:
            return jsonify({"error": "No image file provided"}), 400

        image_file = request.files['image']
        prompt = request.form.get('prompt', '')

        img_bytes = image_file.read()
        img = Image.open(io.BytesIO(img_bytes))

        parts = [img]
        if prompt:
            parts.append(prompt)
        else:
            parts.append("Describe this image.")

        logging.info(f"Received vision prompt for image: {image_file.filename}")

        response = vision_model.generate_content(parts)
        return jsonify({"response": response.text})

    except Exception as e:
        logging.error(f"Error in get_vision_response: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/process-document', methods=['POST'])
def process_document():
    """Endpoint to process a document for RAG."""
    try:
        global collection
        if 'file' not in request.files:
            return jsonify({"error": "No file provided"}), 400

        doc_file = request.files['file']
        filename = doc_file.filename
        file_ext = os.path.splitext(filename)[1].lower()

        # Check for supported file types
        supported_extensions = ['.txt', '.docx', '.pdf', '.xlsx', '.xls', '.csv']
        if file_ext not in supported_extensions:
            return jsonify({"error": f"Unsupported file type. Please upload one of: {', '.join(supported_extensions)}"}), 415

        # Get text from the document
        document_text = get_document_text(doc_file, file_ext)
        if not document_text:
            return jsonify({"error": "Could not extract text from the document."}), 500

        # Split the document text into chunks
        text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
        docs = text_splitter.split_text(document_text)

        # Clear any existing collection
        try:
            client.delete_collection(name="document_chunks")
            logging.info("Existing document collection deleted.")
        except Exception:
            pass # Ignore if the collection doesn't exist

        # Create a new collection and embed the chunks
        collection = client.create_collection(
            name="document_chunks",
            embedding_function=GenAIEmbeddingFunction()
        )
        
        # Add documents to the collection
        ids = [f"doc_{i}" for i in range(len(docs))]
        collection.add(
            documents=docs,
            ids=ids
        )

        logging.info(f"Successfully processed and embedded {len(docs)} chunks from {filename}.")
        return jsonify({"message": f"Successfully processed and embedded {len(docs)} chunks from {filename}."})

    except Exception as e:
        logging.error(f"Error in process_document: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/query-document', methods=['POST'])
def query_document():
    """Endpoint to query the embedded document."""
    try:
        global collection
        data = request.json
        prompt = data.get('prompt')
        
        if collection is None:
            return jsonify({"error": "No document has been processed. Please upload a file first."}), 400
        
        if not prompt:
            return jsonify({"error": "No prompt provided"}), 400

        # Query the ChromaDB collection for the most relevant chunks
        results = collection.query(
            query_texts=[prompt],
            n_results=3 # Get the top 3 most relevant chunks
        )
        
        # Combine the original prompt with the retrieved chunks
        context_text = "\n\n".join(results['documents'][0])
        full_prompt = f"Answer the following question based only on the provided context:\n\nContext:\n{context_text}\n\nQuestion:\n{prompt}"
        
        # Generate the response using the full prompt
        response = text_model.generate_content(full_prompt)
        logging.info(f"Query for '{prompt}' processed successfully.")
        return jsonify({"response": response.text})

    except Exception as e:
        logging.error(f"Error in query_document: {e}")
        return jsonify({"error": str(e)}), 500
        
@app.route('/api/generate-video', methods=['POST'])
def generate_video():
    """Placeholder endpoint for future video generation functionality."""
    try:
        data = request.json
        prompt = data.get('prompt')
        
        logging.info(f"Received video generation prompt: {prompt}")
        return jsonify({"response": "Video generation is not yet supported by the Gemini API. This feature is a placeholder."})

    except Exception as e:
        logging.error(f"Error in generate_video: {e}")
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    # Binds to all interfaces to allow external access.
    app.run(debug=True, host='0.0.0.0')
