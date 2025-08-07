from flask import Flask, request
import threading
from bot_main import run_bot_loop  # Your main bot loop

app = Flask(__name__)

@app.route('/')
def index():
    return "Toshi Sandiego Bot is alive!"

@app.route('/run-bot')
def run_bot():
    threading.Thread(target=run_bot_loop).start()
    return "Bot is running!"

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=10000)
