# Ollama Integration

This module integrates the Ollama Model Monitor with the existing ai-monitor system.

## Features
- Fetches current Ollama model information
- Analyzes context sizes for optimal resource allocation
- Generates smart recommendations for model usage
- Sends alerts for low-context models

## Usage
```python
from integration.ollama_integration import OllamaIntegration

# Initialize integration
integration = OllamaIntegration()

# Get all model contexts
contexts = integration.get_model_contexts()

# Analyze models for optimal usage
analysis = integration.analyze_context_usage()

# Send alerts if needed
integration.send_integration_alerts()
```