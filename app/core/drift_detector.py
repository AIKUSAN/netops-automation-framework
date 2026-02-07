"""
Core Drift Detection Engine
Compares running configurations against golden templates
"""

import logging
from typing import Dict, List, Optional
from datetime import datetime
import difflib
from nornir import InitNornir
from nornir_napalm.plugins.tasks import napalm_get
from nornir.core.task import Task, Result

logger = logging.getLogger(__name__)

class DriftDetector:
    """Detect configuration drift across network devices"""
    
    def __init__(self, inventory_file: str = "inventory/hosts.yaml"):
        """Initialize Nornir with inventory"""
        self.nr = InitNornir(
            inventory={
                "plugin": "YAMLInventory",
                "options": {
                    "host_file": inventory_file,
                    "group_file": "inventory/groups.yaml",
                    "defaults_file": "inventory/defaults.yaml",
                },
            },
            logging={"enabled": False},
        )
        logger.info(f"Drift detector initialized with {len(self.nr.inventory.hosts)} devices")
    
    async def check_single_device(self, device: str) -> Dict:
        """
        Check drift for a single device
        
        Args:
            device: Device hostname or IP
        
        Returns:
            Dict with drift detection results
        """
        try:
            logger.info(f"Checking drift for device: {device}")
            
            # Get device from inventory
            if device not in self.nr.inventory.hosts:
                raise ValueError(f"Device {device} not found in inventory")
            
            host = self.nr.inventory.hosts[device]
            
            # Fetch running config
            result = self.nr.filter(name=device).run(
                task=napalm_get,
                getters=["config"]
            )
            
            if result[device].failed:
                raise Exception(f"Failed to fetch config: {result[device].exception}")
            
            running_config = result[device].result["config"]["running"]
            
            # Load golden template
            golden_config = self._load_golden_template(device, host.platform)
            
            # Compare configs
            diff = self._compare_configs(running_config, golden_config)
            
            drift_detected = len(diff) > 0
            
            if drift_detected:
                logger.warning(f"Drift detected on {device}: {len(diff)} differences")
            else:
                logger.info(f"No drift detected on {device}")
            
            return {
                "device": device,
                "platform": host.platform,
                "drift_detected": drift_detected,
                "difference_count": len(diff),
                "diff": diff,
                "timestamp": datetime.utcnow().isoformat(),
                "severity": self._calculate_severity(diff)
            }
        
        except Exception as e:
            logger.error(f"Drift check failed for {device}: {str(e)}")
            raise
    
    async def check_device_group(self, group: str) -> Dict:
        """Check drift for all devices in a group"""
        
        devices = [
            host.name 
            for host in self.nr.inventory.hosts.values() 
            if group in host.groups
        ]
        
        logger.info(f"Checking drift for group '{group}': {len(devices)} devices")
        
        results = []
        for device in devices:
            try:
                result = await self.check_single_device(device)
                results.append(result)
            except Exception as e:
                results.append({
                    "device": device,
                    "drift_detected": False,
                    "error": str(e)
                })
        
        drifts_detected = sum(1 for r in results if r.get("drift_detected"))
        
        return {
            "group": group,
            "devices_checked": len(devices),
            "drifts_detected": drifts_detected,
            "details": results
        }
    
    async def check_all_devices(self) -> Dict:
        """Check drift across entire inventory"""
        
        all_devices = list(self.nr.inventory.hosts.keys())
        logger.info(f"Starting full inventory drift check: {len(all_devices)} devices")
        
        results = []
        for device in all_devices:
            try:
                result = await self.check_single_device(device)
                results.append(result)
            except Exception as e:
                results.append({
                    "device": device,
                    "drift_detected": False,
                    "error": str(e)
                })
        
        drifts_detected = sum(1 for r in results if r.get("drift_detected"))
        
        return {
            "devices_checked": len(all_devices),
            "drifts_detected": drifts_detected,
            "details": results,
            "timestamp": datetime.utcnow().isoformat()
        }
    
    def _load_golden_template(self, device: str, platform: str) -> str:
        """Load golden configuration template"""
        
        template_path = f"templates/{platform}/{device}.conf"
        
        try:
            with open(template_path, 'r') as f:
                return f.read()
        except FileNotFoundError:
            # Try platform-level template
            template_path = f"templates/{platform}/default.conf"
            try:
                with open(template_path, 'r') as f:
                    logger.info(f"Using default template for {device}")
                    return f.read()
            except FileNotFoundError:
                raise FileNotFoundError(f"No golden template found for {device}")
    
    def _compare_configs(self, running: str, golden: str) -> str:
        """Generate unified diff between configs"""
        
        running_lines = running.splitlines(keepends=True)
        golden_lines = golden.splitlines(keepends=True)
        
        diff = difflib.unified_diff(
            golden_lines,
            running_lines,
            fromfile='golden_config',
            tofile='running_config',
            lineterm=''
        )
        
        return ''.join(diff)
    
    def _calculate_severity(self, diff: str) -> str:
        """Calculate drift severity based on changes"""
        
        critical_keywords = ['no ip', 'shutdown', 'no route', 'no bgp']
        high_keywords = ['password', 'community', 'key', 'secret']
        
        diff_lower = diff.lower()
        
        if any(keyword in diff_lower for keyword in critical_keywords):
            return "critical"
        elif any(keyword in diff_lower for keyword in high_keywords):
            return "high"
        elif len(diff) > 1000:
            return "medium"
        else:
            return "low"
    
    def map_files_to_devices(self, files_changed: List[str]) -> List[str]:
        """Map changed template files to affected devices"""
        
        affected_devices = []
        
        for file_path in files_changed:
            if file_path.startswith("templates/"):
                # Extract device name from path: templates/cisco_ios/router1.conf
                parts = file_path.split('/')
                if len(parts) >= 3 and parts[2] != 'default.conf':
                    device_name = parts[2].replace('.conf', '')
                    affected_devices.append(device_name)
                elif parts[2] == 'default.conf':
                    # Default template affects all devices of that platform
                    platform = parts[1]
                    devices = [
                        host.name 
                        for host in self.nr.inventory.hosts.values()
                        if host.platform == platform
                    ]
                    affected_devices.extend(devices)
        
        return list(set(affected_devices))  # Remove duplicates
