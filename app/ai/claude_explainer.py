"""
Anthropic Claude Integration for Config Change Explanation
Uses Claude 3.5 Sonnet for detailed technical explanations
"""

import os
import logging
from typing import Dict, List, Optional
from anthropic import AsyncAnthropic

logger = logging.getLogger(__name__)

class ClaudeExplainer:
    """Explain network configuration changes using Claude"""
    
    def __init__(self):
        """Initialize Claude API client"""
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set")
        
        self.client = AsyncAnthropic(api_key=api_key)
        
        self.model_name = os.getenv("CLAUDE_MODEL", "claude-3-5-sonnet-20241022")
        self.temperature = float(os.getenv("AI_TEMPERATURE", "0.2"))
        self.max_tokens = int(os.getenv("AI_MAX_TOKENS", "4096"))
        
        logger.info(f"Claude explainer initialized with model: {self.model_name}")
    
    async def explain_changes(
        self,
        diff: str,
        platform: str,
        target_audience: str = "senior_engineer"
    ) -> Dict:
        """
        Generate human-readable explanation of config changes
        
        Args:
            diff: Configuration diff
            platform: Device platform
            target_audience: senior_engineer, junior_engineer, or manager
        
        Returns:
            Dict with explanation and details
        """
        try:
            prompt = self._build_explanation_prompt(diff, platform, target_audience)
            
            logger.info(f"Requesting explanation from Claude for {platform} config")
            
            message = await self.client.messages.create(
                model=self.model_name,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                system=self._get_system_prompt(platform),
                messages=[
                    {
                        "role": "user",
                        "content": prompt
                    }
                ]
            )
            
            explanation_text = message.content[0].text
            
            # Parse response into structured format
            explanation = self._parse_explanation(explanation_text, target_audience)
            
            logger.info(f"Claude explanation generated - {len(explanation_text)} chars")
            
            return explanation
        
        except Exception as e:
            logger.error(f"Claude explanation failed: {str(e)}")
            raise
    
    def _get_system_prompt(self, platform: str) -> str:
        """System prompt defining Claude's role"""
        
        return f"""You are an expert network engineer with 15+ years of experience specializing in {platform} configurations. 

Your role is to:
- Explain configuration changes in clear, precise technical language
- Identify potential risks and impacts
- Provide actionable recommendations
- Use industry-standard terminology
- Be thorough but concise

You have deep knowledge of:
- {platform} CLI syntax and best practices
- Routing protocols (OSPF, BGP, EIGRP)
- Switching technologies (VLANs, STP, VPC)
- Security features (ACLs, firewalls, IPSec)
- QoS and traffic management
- Network troubleshooting methodologies"""
    
    def _build_explanation_prompt(
        self,
        diff: str,
        platform: str,
        target_audience: str
    ) -> str:
        """Build prompt for Claude"""
        
        audience_context = {
            "senior_engineer": "Provide detailed technical analysis for an experienced network engineer.",
            "junior_engineer": "Explain in educational detail, defining technical terms and concepts.",
            "manager": "Focus on business impact, risks, and high-level overview without deep technical details."
        }
        
        prompt = f"""{audience_context.get(target_audience, audience_context["senior_engineer"])}

**Configuration Diff to Analyze:**
```
{diff}
```

**Please provide:**

1. **Executive Summary** (2-3 sentences)
   - What changed at a high level
   - Why this change matters

2. **Detailed Breakdown**
   - Line-by-line analysis of significant changes
   - Technical implications of each change
   - How these changes interact with existing config

3. **Impact Assessment**
   - Services/features affected
   - User experience impact
   - Performance considerations
   - Security implications

4. **Risk Analysis**
   - What could go wrong
   - Probability and severity of risks
   - Mitigation strategies

5. **Deployment Recommendations**
   - Best time to deploy (maintenance window?)
   - Pre-deployment checks
   - Post-deployment validation
   - Rollback plan

6. **Related Configurations**
   - Other devices that may need updates
   - Dependent services to monitor

Be specific, actionable, and prioritize clarity."""

        return prompt
    
    def _parse_explanation(self, text: str, audience: str) -> Dict:
        """Parse Claude's response into structured format"""
        
        explanation = {
            "summary": "",
            "detailed_analysis": "",
            "recommendations": [],
            "risk_level": "unknown",
            "features": [],
            "target_audience": audience,
            "raw_explanation": text
        }
        
        # Extract summary (first paragraph after "Executive Summary")
        if "Executive Summary" in text or "Summary" in text:
            summary_start = text.find("Summary")
            if summary_start > 0:
                summary_section = text[summary_start:summary_start+500]
                lines = summary_section.split('\n')
                summary_text = []
                for line in lines[1:]:  # Skip header line
                    if line.strip() and not line.startswith('#') and not line.startswith('**'):
                        summary_text.append(line.strip())
                    if len(summary_text) >= 2:
                        break
                explanation["summary"] = ' '.join(summary_text)
        
        # Extract recommendations
        recommendations = []
        in_recommendations = False
        
        for line in text.split('\n'):
            if "Recommendation" in line or "Deployment" in line:
                in_recommendations = True
            elif in_recommendations:
                if line.strip().startswith(('-', '*', '•')):
                    rec = line.strip().lstrip('-*•').strip()
                    if rec and len(rec) > 10:
                        recommendations.append(rec)
                elif line.startswith('**') or line.startswith('#'):
                    in_recommendations = False
        
        explanation["recommendations"] = recommendations[:6]
        
        # Store full detailed analysis
        explanation["detailed_analysis"] = text
        
        return explanation
    
    async def compare_configurations(
        self,
        config_a: str,
        config_b: str,
        device_name: str,
        platform: str
    ) -> Dict:
        """
        Use Claude to compare two complete configurations
        
        Args:
            config_a: First configuration (e.g., current)
            config_b: Second configuration (e.g., golden template)
            device_name: Device identifier
            platform: Platform type
        
        Returns:
            Detailed comparison analysis
        """
        
        prompt = f"""Compare these two {platform} configurations for device {device_name}:

**Configuration A (Current):**
```
{config_a[:3000]}
```

**Configuration B (Target/Golden):**
```
{config_b[:3000]}
```

**Analysis Requested:**
1. Key differences between the configurations
2. Which configuration follows best practices
3. Security implications of differences
4. Recommended path forward

Provide actionable technical guidance."""

        message = await self.client.messages.create(
            model=self.model_name,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            system=self._get_system_prompt(platform),
            messages=[{"role": "user", "content": prompt}]
        )
        
        return {
            "device": device_name,
            "comparison": message.content[0].text,
            "configs_compared": 2
        }
    
    async def troubleshoot_with_context(
        self,
        issue_description: str,
        device_logs: str,
        device_config: str,
        platform: str
    ) -> str:
        """
        Advanced troubleshooting using Claude with full context
        
        Args:
            issue_description: User-reported problem
            device_logs: Recent syslog/error logs
            device_config: Current device configuration
            platform: Platform type
        
        Returns:
            Troubleshooting guidance
        """
        
        prompt = f"""**Troubleshooting Request:**

**Reported Issue:**
{issue_description}

**Recent Logs:**
```
{device_logs[:2000]}
```

**Device Configuration (Relevant Sections):**
```
{device_config[:2000]}
```

**Platform:** {platform}

**Please provide:**
1. Root cause analysis based on logs and config
2. Step-by-step troubleshooting procedure
3. Diagnostic commands to run
4. Recommended fix with exact commands
5. Prevention strategies for the future

Be thorough and technical."""

        message = await self.client.messages.create(
            model=self.model_name,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            system=self._get_system_prompt(platform),
            messages=[{"role": "user", "content": prompt}]
        )
        
        return message.content[0].text
