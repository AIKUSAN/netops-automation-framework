"""
Google Gemini Integration for Network Config Analysis
Uses Gemini 1.5 Pro for intelligent config diff analysis
"""

import os
import logging
from typing import Dict, List, Optional
import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold

logger = logging.getLogger(__name__)

class GeminiAnalyzer:
    """Analyze network configuration changes using Google Gemini"""
    
    def __init__(self):
        """Initialize Gemini API client"""
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY environment variable not set")
        
        genai.configure(api_key=api_key)
        
        # Configure Gemini model
        self.model_name = os.getenv("GEMINI_MODEL", "gemini-1.5-pro")
        self.model = genai.GenerativeModel(
            model_name=self.model_name,
            generation_config={
                "temperature": float(os.getenv("AI_TEMPERATURE", "0.2")),
                "top_p": 0.95,
                "top_k": 40,
                "max_output_tokens": int(os.getenv("AI_MAX_TOKENS", "4096")),
            },
            safety_settings={
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
            }
        )
        
        logger.info(f"Gemini analyzer initialized with model: {self.model_name}")
    
    async def analyze_config_diff(
        self,
        diff: str,
        device_type: str,
        context: Optional[str] = None
    ) -> Dict:
        """
        Analyze configuration diff using Gemini
        
        Args:
            diff: Configuration diff text
            device_type: Platform (cisco_ios, juniper_junos, etc.)
            context: Additional context about the change
        
        Returns:
            Dict with analysis results
        """
        try:
            prompt = self._build_analysis_prompt(diff, device_type, context)
            
            logger.info(f"Analyzing {len(diff)} character diff with Gemini")
            
            response = await self._generate_response(prompt)
            
            # Parse structured response
            analysis = self._parse_analysis_response(response)
            
            logger.info(f"Gemini analysis complete - Risk: {analysis.get('risk_level')}")
            
            return analysis
        
        except Exception as e:
            logger.error(f"Gemini analysis failed: {str(e)}")
            raise
    
    def _build_analysis_prompt(
        self,
        diff: str,
        device_type: str,
        context: Optional[str] = None
    ) -> str:
        """Build structured prompt for Gemini"""
        
        prompt = f"""You are an expert network engineer analyzing configuration changes for a {device_type} device.

**Task:** Analyze the following configuration diff and provide a detailed technical assessment.

**Configuration Diff:**
```
{diff}
```

{f"**Additional Context:** {context}" if context else ""}

**Please provide analysis in the following structured format:**

1. **Summary:** Brief 1-2 sentence overview of the change

2. **Impacted Features:** List specific network features affected (routing, switching, security, QoS, etc.)

3. **Risk Assessment:**
   - Risk Level: LOW, MEDIUM, HIGH, or CRITICAL
   - Justification for risk level
   - Potential failure scenarios

4. **Recommendations:**
   - Pre-deployment validation steps
   - Rollback procedure
   - Monitoring points after deployment

5. **Best Practices Check:**
   - Does this change follow {device_type} best practices?
   - Any security concerns?
   - Any performance impacts?

6. **Dependencies:**
   - Other devices that may need updates
   - Required prerequisite changes

Be specific, technical, and concise. Focus on actionable insights."""

        return prompt
    
    async def _generate_response(self, prompt: str) -> str:
        """Generate response from Gemini API"""
        try:
            # Use generate_content_async for async support
            response = self.model.generate_content(prompt)
            
            if not response or not response.text:
                raise ValueError("Empty response from Gemini")
            
            return response.text
        
        except Exception as e:
            logger.error(f"Gemini API call failed: {str(e)}")
            raise
    
    def _parse_analysis_response(self, response: str) -> Dict:
        """Parse Gemini response into structured format"""
        
        # Basic parsing - extract key sections
        analysis = {
            "summary": "",
            "risk_level": "unknown",
            "recommendations": [],
            "features": [],
            "concerns": [],
            "raw_response": response
        }
        
        # Extract risk level
        if "CRITICAL" in response.upper():
            analysis["risk_level"] = "critical"
        elif "HIGH" in response.upper():
            analysis["risk_level"] = "high"
        elif "MEDIUM" in response.upper():
            analysis["risk_level"] = "medium"
        elif "LOW" in response.upper():
            analysis["risk_level"] = "low"
        
        # Extract summary (first paragraph)
        lines = response.strip().split('\n')
        for line in lines:
            if line.strip() and not line.startswith('#'):
                analysis["summary"] = line.strip()
                break
        
        # Extract recommendations (lines starting with - or *)
        recommendations = []
        in_recommendations = False
        
        for line in lines:
            if "Recommendation" in line:
                in_recommendations = True
            elif in_recommendations and (line.strip().startswith('-') or line.strip().startswith('*')):
                rec = line.strip().lstrip('-*').strip()
                if rec:
                    recommendations.append(rec)
        
        analysis["recommendations"] = recommendations[:5]  # Limit to top 5
        
        return analysis
    
    async def generate_remediation_plan(
        self,
        device: str,
        current_config: str,
        golden_template: str,
        device_type: str
    ) -> Dict:
        """
        Generate remediation plan using Gemini
        
        Args:
            device: Device hostname
            current_config: Current running config
            golden_template: Target golden config
            device_type: Platform type
        
        Returns:
            Dict with remediation commands
        """
        
        prompt = f"""You are generating a remediation plan for a {device_type} device named {device}.

**Current Configuration (Excerpt):**
```
{current_config[:2000]}  # Limit to first 2000 chars
```

**Golden Template (Target):**
```
{golden_template[:2000]}
```

**Task:** Generate the exact CLI commands needed to bring this device into compliance with the golden template.

**Requirements:**
1. Commands must be valid {device_type} CLI syntax
2. Use configuration mode commands only
3. Include rollback safety commands
4. Add comments explaining critical changes
5. Order commands properly (dependencies first)

**Output Format:**
Provide ONLY the CLI commands, one per line, ready to be executed.
Do not include explanations or markdown formatting in the command list."""

        response = await self._generate_response(prompt)
        
        # Extract commands from response
        commands = [
            line.strip()
            for line in response.split('\n')
            if line.strip() and not line.startswith('#')
        ]
        
        return {
            "device": device,
            "commands": commands,
            "command_count": len(commands),
            "estimated_duration": len(commands) * 2  # 2 seconds per command
        }

    async def explain_error(self, error_message: str, device_type: str) -> str:
        """
        Use Gemini to explain and troubleshoot network errors
        
        Args:
            error_message: Error or log message
            device_type: Platform type
        
        Returns:
            Human-readable explanation and troubleshooting steps
        """
        
        prompt = f"""Explain the following {device_type} error message to a network engineer:

**Error Message:**
{error_message}

Provide:
1. Plain English explanation of what this error means
2. Most likely root causes
3. Step-by-step troubleshooting procedure
4. How to permanently fix the issue

Be concise but thorough."""

        response = await self._generate_response(prompt)
        
        return response
