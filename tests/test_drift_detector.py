"""
Unit Tests for Drift Detector
"""

import pytest
from unittest.mock import Mock, patch, MagicMock
from app.core.drift_detector import DriftDetector

@pytest.fixture
def mock_nornir():
    """Mock Nornir instance"""
    with patch('app.core.drift_detector.InitNornir') as mock:
        nr_instance = MagicMock()
        nr_instance.inventory.hosts = {
            'test-device': MagicMock(
                platform='cisco_ios',
                groups=['core', 'production']
            )
        }
        mock.return_value = nr_instance
        yield nr_instance

@pytest.fixture
def drift_detector(mock_nornir):
    """Drift detector instance"""
    return DriftDetector()

class TestDriftDetector:
    """Test drift detection functionality"""
    
    def test_initialization(self, drift_detector, mock_nornir):
        """Test drift detector initializes correctly"""
        assert drift_detector.nr is not None
        assert len(drift_detector.nr.inventory.hosts) == 1
    
    @pytest.mark.asyncio
    async def test_check_single_device_no_drift(self, drift_detector, mock_nornir):
        """Test drift check when no drift exists"""
        
        # Mock NAPALM get config result
        mock_result = {
            'test-device': MagicMock(
                failed=False,
                result={
                    'config': {
                        'running': 'hostname test-device\ninterface GigabitEthernet0/0\n ip address 192.168.1.1 255.255.255.0'
                    }
                }
            )
        }
        
        mock_nornir.filter.return_value.run.return_value = mock_result
        
        # Mock golden template
        with patch.object(drift_detector, '_load_golden_template') as mock_template:
            mock_template.return_value = 'hostname test-device\ninterface GigabitEthernet0/0\n ip address 192.168.1.1 255.255.255.0'
            
            result = await drift_detector.check_single_device('test-device')
            
            assert result['device'] == 'test-device'
            assert result['platform'] == 'cisco_ios'
            assert result['drift_detected'] == False
            assert result['difference_count'] == 0
    
    @pytest.mark.asyncio
    async def test_check_single_device_with_drift(self, drift_detector, mock_nornir):
        """Test drift check when drift exists"""
        
        # Mock NAPALM result with different config
        mock_result = {
            'test-device': MagicMock(
                failed=False,
                result={
                    'config': {
                        'running': 'hostname test-device\ninterface GigabitEthernet0/0\n ip address 192.168.1.2 255.255.255.0'
                    }
                }
            )
        }
        
        mock_nornir.filter.return_value.run.return_value = mock_result
        
        # Mock golden template with different IP
        with patch.object(drift_detector, '_load_golden_template') as mock_template:
            mock_template.return_value = 'hostname test-device\ninterface GigabitEthernet0/0\n ip address 192.168.1.1 255.255.255.0'
            
            result = await drift_detector.check_single_device('test-device')
            
            assert result['device'] == 'test-device'
            assert result['drift_detected'] == True
            assert result['difference_count'] > 0
            assert '192.168.1.2' in result['diff'] or '192.168.1.1' in result['diff']
    
    def test_calculate_severity_critical(self, drift_detector):
        """Test severity calculation for critical changes"""
        diff = "- interface GigabitEthernet0/0\n+ no ip address\n+ shutdown"
        
        severity = drift_detector._calculate_severity(diff)
        
        assert severity == 'critical'
    
    def test_calculate_severity_low(self, drift_detector):
        """Test severity calculation for low-risk changes"""
        diff = "- description Old Description\n+ description New Description"
        
        severity = drift_detector._calculate_severity(diff)
        
        assert severity == 'low'
    
    def test_map_files_to_devices(self, drift_detector, mock_nornir):
        """Test mapping changed files to affected devices"""
        
        files_changed = [
            'templates/cisco_ios/test-device.conf',
            'templates/cisco_ios/default.conf',
            'README.md'
        ]
        
        affected = drift_detector.map_files_to_devices(files_changed)
        
        # Should include test-device from specific template
        assert 'test-device' in affected
    
    @pytest.mark.asyncio
    async def test_check_device_group(self, drift_detector, mock_nornir):
        """Test checking drift for device group"""
        
        # Mock check_single_device method
        with patch.object(drift_detector, 'check_single_device') as mock_check:
            mock_check.return_value = {
                'device': 'test-device',
                'drift_detected': True,
                'difference_count': 5
            }
            
            result = await drift_detector.check_device_group('core')
            
            assert result['group'] == 'core'
            assert result['devices_checked'] > 0
            assert result['drifts_detected'] >= 0
