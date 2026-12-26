#!/usr/bin/env python3
"""
Integration of Ollama Model Monitor with existing ai-monitor system
Enables smart resource management based on model context sizes
"""
import json
import requests
import sys
import time
from pathlib import Path

# Add project root to Python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from util.alerts import send_ntfy_alerts

class OllamaIntegration:
    def __init__(self):
        self.monitor_url = "http://localhost:5001"
        self.model_contexts = {}
        
    def get_model_contexts(self):
        """Fetch current model contexts from monitor service"""
        try:
            response = requests.get(f"{self.monitor_url}/status", timeout=10)
            response.raise_for_status()
            data = response.json()
            
            self.model_contexts = data.get('contexts', [])
            return self.model_contexts
        except Exception as e:
            print(f"Error fetching model contexts: {e}")
            return []
    
    def get_active_model_context(self, model_name):
        """Get context size for a specific active model"""
        contexts = self.get_model_contexts()
        for model in contexts:
            if model['name'] == model_name:
                return model.get('context_size')
        return None
    
    def get_available_models(self):
        """Get list of all currently loaded models"""
        contexts = self.get_model_contexts()
        return [model['name'] for model in contexts]
    
    def analyze_context_usage(self):
        """Analyze which models have optimal context sizes"""
        contexts = self.get_model_contexts()
        analysis = {
            'model_analyses': [],
            'warnings': []
        }
        
        for context in contexts:
            model_name = context['name']
            context_size = context['context_size']
            
            model_analysis = {
                'model': model_name,
                'context_size': context_size,
                'recommendation': 'optimal'
            }
            
            if context_size and context_size < 2048:
                model_analysis['recommendation'] = 'low_context'
                model_analysis['warning'] = f'Model {model_name} has low context size ({context_size})'
                analysis['warnings'].append(model_analysis['warning'])
            
            analysis['model_analyses'].append(model_analysis)
        
        return analysis
    
    def generate_resource_report(self):
        """Generate comprehensive resource usage report"""
        analysis = self.analyze_context_usage()
        
        report = {
            'timestamp': int(time.time()),
            'models': self.get_available_models(),
            'context_analysis': analysis,
            'total_models': len(self.get_available_models())
        }
        
        return report
    
    def send_integration_alerts(self):
        """Send alerts based on context analysis"""
        analysis = self.analyze_context_usage()
        if analysis['warnings']:
            send_ntfy_alerts(analysis['warnings'])

# Example usage
if __name__ == "__main__":
    integration = OllamaIntegration()
    
    print("Ollama Integration Test")
    print("=" * 30)
    
    # Get model contexts
    contexts = integration.get_model_contexts()
    if contexts:
        print(f"Found {len(contexts)} models")
        for model in contexts:
            print(f"  - {model['name']}: {model['context_size']} tokens")
    else:
        print("No models found")
    
    # Generate analysis
    analysis = integration.analyze_context_usage()
    print("\nAnalysis:")
    for model_analysis in analysis['model_analyses']:
        print(f"  {model_analysis['model']}: {model_analysis['recommendation']}")
    
    if analysis['warnings']:
        print("\nWarnings:")
        for warning in analysis['warnings']:
            print(f"  ⚠️  {warning}")
    
    print("\nIntegration complete")