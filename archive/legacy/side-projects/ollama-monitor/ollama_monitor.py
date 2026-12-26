#!/usr/bin/env python3
"""
Ollama Model Monitor Service
Monitors Ollama models and their context sizes
"""
import json
import time
import requests
import sys
from flask import Flask, jsonify
from pathlib import Path

# Add the project root to Python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from util.alerts import send_ntfy_alerts

# Configuration
OLLAMA_API_URL = "http://127.0.0.1:11434/api/ps"
OLLAMA_MODEL_INFO_URL = "http://127.0.0.1:11434/api/show"

app = Flask(__name__)

def get_ollama_models():
    """Get currently loaded Ollama models"""
    try:
        response = requests.get(OLLAMA_API_URL, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        models = []
        for model in data.get('models', []):
            models.append({
                'name': model.get('name'),
                'size': model.get('size'),
                'modified_at': model.get('modified_at'),
            })
        return models
    except requests.RequestException as e:
        print(f"Error fetching Ollama models: {e}")
        return []

def get_model_context_size(model_name):
    """Get context size for a specific model"""
    try:
        url = f"{OLLAMA_MODEL_INFO_URL}/{model_name}"
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        # Extract context window size from model info
        model_info = data.get('model_info', {})
        if 'general' in model_info:
            # Some models have context window in general section
            context_window = model_info['general'].get('context_window')
            if context_window:
                return context_window
        
        # Look for context size in different possible locations
        for key, value in model_info.items():
            if isinstance(value, dict):
                if 'context_window' in value:
                    return value['context_window']
                if 'max_context_length' in value:
                    return value['max_context_length']
        
        return None
    except Exception as e:
        print(f"Error getting model info for {model_name}: {e}")
        return None

def get_all_model_contexts():
    """Get context sizes for all currently loaded models"""
    models = get_ollama_models()
    model_contexts = []
    
    for model in models:
        model_name = model['name']
        context_size = get_model_context_size(model_name)
        model_contexts.append({
            'name': model_name,
            'size': model['size'],
            'context_size': context_size,
            'modified_at': model['modified_at']
        })
    
    return model_contexts

@app.route('/health')
def health():
    """Health check endpoint"""
    return jsonify({'status': 'healthy'})

@app.route('/models')
def models():
    """Get all Ollama models with context sizes"""
    contexts = get_all_model_contexts()
    return jsonify({
        'models': contexts,
        'timestamp': int(time.time())
    })

@app.route('/models/context')
def model_context():
    """Get a specific model's context size"""
    model_name = request.args.get('model')
    if not model_name:
        return jsonify({'error': 'Model name required'}), 400
    
    context_size = get_model_context_size(model_name)
    return jsonify({
        'model': model_name,
        'context_size': context_size,
        'timestamp': int(time.time())
    })

@app.route('/status')
def status():
    """Comprehensive status"""
    models = get_ollama_models()
    contexts = get_all_model_contexts()
    
    # Send alerts for models with small context sizes
    small_context_alerts = []
    for model in contexts:
        context_size = model.get('context_size')
        if context_size and context_size < 2048:  # Alert if context < 2k tokens
            small_context_alerts.append(f"⚠️  Model {model['name']} has small context size: {context_size} tokens")
    
    if small_context_alerts:
        send_ntfy_alerts(small_context_alerts)
    
    return jsonify({
        'models': models,
        'contexts': contexts,
        'total_models': len(models),
        'timestamp': int(time.time())
    })

def main():
    """Main function"""
    print("Starting Ollama Model Monitor...")
    
    # Initial check and alert
    try:
        contexts = get_all_model_contexts()
        if contexts:
            print(f"Found {len(contexts)} Ollama models")
            for model in contexts:
                print(f"  - {model['name']}: {model['context_size']} tokens")
        else:
            print("No Ollama models found")
    except Exception as e:
        print(f"Error during startup check: {e}")
    
    print("Ollama Model Monitor started on port 5001")
    print("Endpoints:")
    print("  /health - Health check")
    print("  /models - List all models with context sizes")
    print("  /status - Comprehensive status")
    
    app.run(host='0.0.0.0', port=5001, debug=False)

if __name__ == "__main__":
    main()