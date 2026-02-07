"""
Integration Tests for AI Analyzers (Gemini + Claude)
"""

import pytest
import os
from unittest.mock import Mock, patch, AsyncMock
from app.ai.gemini_analyzer import GeminiAnalyzer
from app.ai.claude_explainer import ClaudeExplainer

# Sample config diff for testing
SAMPLE_DIFF = """
--- golden_config
+++ running_config
@@ -10,7 +10,7 @@
 interface GigabitEthernet0/0
  description WAN Uplink
- ip address 203.0.113.1 255.255.255.252
+ ip address 203.0.113.5 255.255.255.252
  no shutdown
"""

@pytest.fixture
def mock_gemini_api():
    """Mock Google Gemini API"""
    with patch('google.generativeai.configure'):
        with patch('google.generativeai.GenerativeModel') as mock_model:
            mock_response = Mock()
            mock_response.text = """
            **Summary:** IP address changed on WAN interface from .1 to .5
            
            **Risk Level:** MEDIUM
            
            **Recommendations:**
            - Verify routing table updates
            - Confirm BGP peering status
            - Update DNS records
            """
            
            mock_model.return_value.generate_content.return_value = mock_response
            yield mock_model

@pytest.fixture
def mock_claude_api():
    """Mock Anthropic Claude API"""
    with patch('anthropic.AsyncAnthropic') as mock_client:
        mock_message = Mock()
        mock_message.content = [Mock(text="""
        **Executive Summary:**
        The WAN uplink IP address has been modified, which will impact external routing.
        
        **Detailed Breakdown:**
        - Interface: GigabitEthernet0/0
        - Previous IP: 203.0.113.1/30
        - New IP: 203.0.113.5/30
        
        **Impact Assessment:**
        - BGP sessions will reset
        - Temporary connectivity loss expected
        - Estimated downtime: 2-5 minutes
        
        **Recommendations:**
        - Schedule during maintenance window
        - Notify ISP of IP change
        - Prepare rollback plan
        """)]
        
        mock_client.return_value.messages.create = AsyncMock(return_value=mock_message)
        yield mock_client

class TestGeminiAnalyzer:
    """Test Gemini integration"""
    
    def test_initialization(self, mock_gemini_api):
        """Test Gemini analyzer initializes"""
        os.environ['GOOGLE_API_KEY'] = 'test_key'
        
        analyzer = GeminiAnalyzer()
        
        assert analyzer.model_name == 'gemini-1.5-pro'
        assert analyzer.model is not None
    
    @pytest.mark.asyncio
    async def test_analyze_config_diff(self, mock_gemini_api):
        """Test config diff analysis"""
        os.environ['GOOGLE_API_KEY'] = 'test_key'
        
        analyzer = GeminiAnalyzer()
        
        result = await analyzer.analyze_config_diff(
            diff=SAMPLE_DIFF,
            device_type='cisco_ios'
        )
        
        assert 'summary' in result
        assert 'risk_level' in result
        assert 'recommendations' in result
        assert result['risk_level'] in ['low', 'medium', 'high', 'critical', 'unknown']
    
    @pytest.mark.asyncio
    async def test_generate_remediation_plan(self, mock_gemini_api):
        """Test remediation plan generation"""
        os.environ['GOOGLE_API_KEY'] = 'test_key'
        
        analyzer = GeminiAnalyzer()
        
        mock_response = Mock()
        mock_response.text = """
        configure terminal
        interface GigabitEthernet0/0
         ip address 203.0.113.1 255.255.255.252
        end
        write memory
        """
        analyzer.model.generate_content.return_value = mock_response
        
        result = await analyzer.generate_remediation_plan(
            device='test-router',
            current_config='interface GigabitEthernet0/0\n ip address 203.0.113.5 255.255.255.252',
            golden_template='interface GigabitEthernet0/0\n ip address 203.0.113.1 255.255.255.252',
            device_type='cisco_ios'
        )
        
        assert 'device' in result
        assert 'commands' in result
        assert len(result['commands']) > 0

class TestClaudeExplainer:
    """Test Claude integration"""
    
    def test_initialization(self, mock_claude_api):
        """Test Claude explainer initializes"""
        os.environ['ANTHROPIC_API_KEY'] = 'test_key'
        
        explainer = ClaudeExplainer()
        
        assert explainer.model_name == 'claude-3-5-sonnet-20241022'
        assert explainer.client is not None
    
    @pytest.mark.asyncio
    async def test_explain_changes(self, mock_claude_api):
        """Test config change explanation"""
        os.environ['ANTHROPIC_API_KEY'] = 'test_key'
        
        explainer = ClaudeExplainer()
        
        result = await explainer.explain_changes(
            diff=SAMPLE_DIFF,
            platform='cisco_ios',
            target_audience='senior_engineer'
        )
        
        assert 'summary' in result
        assert 'detailed_analysis' in result
        assert 'recommendations' in result
        assert 'target_audience' in result
        assert result['target_audience'] == 'senior_engineer'
    
    @pytest.mark.asyncio
    async def test_troubleshoot_with_context(self, mock_claude_api):
        """Test troubleshooting with full context"""
        os.environ['ANTHROPIC_API_KEY'] = 'test_key'
        
        explainer = ClaudeExplainer()
        
        result = await explainer.troubleshoot_with_context(
            issue_description="BGP peering down",
            device_logs="BGP-5-ADJCHANGE: neighbor 10.0.0.2 Down",
            device_config="router bgp 65001\n neighbor 10.0.0.2 remote-as 65002",
            platform='cisco_ios'
        )
        
        assert isinstance(result, str)
        assert len(result) > 50  # Should be a detailed response
