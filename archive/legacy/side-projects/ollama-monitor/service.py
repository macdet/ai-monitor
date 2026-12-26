#!/usr/bin/env python3
"""
Ollama Model Monitor Service
Systemd service integration
"""
import sys
import os
from pathlib import Path

# Add project to path
project_dir = str(Path(__file__).parent)
sys.path.insert(0, project_dir)

from ollama_monitor import get_all_model_contexts, get_ollama_models

def main():
    """Main service function"""
    print("Ollama Model Monitor Service")
    print("=" * 30)
    
    # Get models and their contexts
    models = get_ollama_models()
    contexts = get_all_model_contexts()
    
    print(f"Total models: {len(models)}")
    print("-" * 30)
    
    for model in contexts:
        print(f"Model: {model['name']}")
        print(f"  Size: {model['size']}")
        print(f"  Context: {model['context_size']} tokens")
        print()

if __name__ == "__main__":
    main()