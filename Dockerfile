FROM python:3.11

# Set the working directory inside the container
WORKDIR ./

# Copy the requirements file into the container
COPY requirements.txt .

# Install the Python dependencies. The --no-cache-dir flag helps keep the image size small.
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application's source code into the container
# This includes app.py, the src directory, and the .env file
COPY . .

# Expose the port that the Flask app will run on.
EXPOSE 5000

# Define the command to run the application.
# The `flask run` command is more suitable for development.
# For production, you would use a production-ready server like Gunicorn.
# However, based on your app.py, this command will work for your current setup.
CMD ["python", "app.py"]
