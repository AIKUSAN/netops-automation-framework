"""
Auto-Remediation Engine
Automatically fixes configuration drift with rollback support
"""

import logging
from typing import Dict, List, Optional
from datetime import datetime
import os
from nornir import InitNornir
from nornir_napalm.plugins.tasks import napalm_configure
from nornir.core.task import Task, Result

logger = logging.getLogger(__name__)

class RemediationEngine:
    """Automated configuration remediation"""
    
    def __init__(self, inventory_file: str = "inventory/hosts.yaml"):
        """Initialize remediation engine"""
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
        self.backup_dir = os.getenv("BACKUP_DIR", "/app/backups")
        os.makedirs(self.backup_dir, exist_ok=True)
        
        logger.info("Remediation engine initialized")
    
    async def remediate(
        self,
        device: str,
        dry_run: bool = True,
        force: bool = False,
        backup: bool = True
    ) -> Dict:
        """
        Remediate configuration drift
        
        Args:
            device: Device hostname
            dry_run: Preview changes without applying
            force: Skip confirmation prompts
            backup: Backup config before changes
        
        Returns:
            Dict with remediation results
        """
        try:
            start_time = datetime.utcnow()
            logger.info(f"Starting remediation for {device} (dry_run={dry_run})")
            
            # Get device from inventory
            if device not in self.nr.inventory.hosts:
                raise ValueError(f"Device {device} not found in inventory")
            
            host = self.nr.inventory.hosts[device]
            
            # Create backup if requested
            backup_file = None
            if backup and not dry_run:
                backup_file = await self._create_backup(device)
                logger.info(f"Backup created: {backup_file}")
            
            # Load remediation configuration
            remediation_config = self._load_remediation_config(device, host.platform)
            
            # Apply configuration
            if dry_run:
                # Just show diff
                result = self.nr.filter(name=device).run(
                    task=napalm_configure,
                    configuration=remediation_config,
                    dry_run=True
                )
            else:
                # Actually apply changes
                result = self.nr.filter(name=device).run(
                    task=napalm_configure,
                    configuration=remediation_config,
                    dry_run=False,
                    replace=False  # Merge config, don't replace
                )
            
            if result[device].failed:
                raise Exception(f"Remediation failed: {result[device].exception}")
            
            duration = (datetime.utcnow() - start_time).total_seconds()
            
            response = {
                "device": device,
                "status": "preview" if dry_run else "applied",
                "timestamp": datetime.utcnow().isoformat(),
                "duration": duration,
                "backup_file": backup_file
            }
            
            if dry_run:
                response["diff"] = result[device].result.get("diff", "")
                response["commands"] = self._extract_commands(remediation_config)
            else:
                response["changes"] = result[device].result.get("diff", "").splitlines()
                logger.info(f"Remediation completed for {device} in {duration:.2f}s")
            
            return response
        
        except Exception as e:
            logger.error(f"Remediation failed for {device}: {str(e)}")
            raise
    
    async def rollback(self, device: str, backup_file: str) -> Dict:
        """
        Rollback to previous configuration
        
        Args:
            device: Device hostname
            backup_file: Path to backup file
        
        Returns:
            Dict with rollback results
        """
        try:
            logger.info(f"Rolling back {device} to {backup_file}")
            
            # Load backup configuration
            with open(backup_file, 'r') as f:
                backup_config = f.read()
            
            # Apply backup config
            result = self.nr.filter(name=device).run(
                task=napalm_configure,
                configuration=backup_config,
                dry_run=False,
                replace=True  # Full replace on rollback
            )
            
            if result[device].failed:
                raise Exception(f"Rollback failed: {result[device].exception}")
            
            logger.info(f"Rollback successful for {device}")
            
            return {
                "device": device,
                "status": "rolled_back",
                "backup_file": backup_file,
                "timestamp": datetime.utcnow().isoformat()
            }
        
        except Exception as e:
            logger.error(f"Rollback failed for {device}: {str(e)}")
            raise
    
    async def _create_backup(self, device: str) -> str:
        """Create configuration backup"""
        
        from nornir_napalm.plugins.tasks import napalm_get
        
        # Fetch current config
        result = self.nr.filter(name=device).run(
            task=napalm_get,
            getters=["config"]
        )
        
        if result[device].failed:
            raise Exception(f"Failed to fetch config for backup: {result[device].exception}")
        
        running_config = result[device].result["config"]["running"]
        
        # Save to backup file
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(self.backup_dir, f"{device}_{timestamp}.conf")
        
        with open(backup_file, 'w') as f:
            f.write(running_config)
        
        return backup_file
    
    def _load_remediation_config(self, device: str, platform: str) -> str:
        """Load remediation configuration (golden template)"""
        
        template_path = f"templates/{platform}/{device}.conf"
        
        try:
            with open(template_path, 'r') as f:
                return f.read()
        except FileNotFoundError:
            # Try default template
            template_path = f"templates/{platform}/default.conf"
            with open(template_path, 'r') as f:
                logger.info(f"Using default remediation template for {device}")
                return f.read()
    
    def _extract_commands(self, config: str) -> List[str]:
        """Extract individual commands from configuration"""
        
        commands = []
        for line in config.splitlines():
            line = line.strip()
            if line and not line.startswith('!'):
                commands.append(line)
        
        return commands
    
    async def validate_remediation(self, device: str, expected_config: str) -> bool:
        """
        Validate remediation was successful
        
        Args:
            device: Device hostname
            expected_config: Configuration that should now be active
        
        Returns:
            True if validation passed
        """
        from nornir_napalm.plugins.tasks import napalm_get
        
        # Fetch current config
        result = self.nr.filter(name=device).run(
            task=napalm_get,
            getters=["config"]
        )
        
        if result[device].failed:
            return False
        
        current_config = result[device].result["config"]["running"]
        
        # Simple validation: check if key lines from expected config are present
        expected_lines = [
            line.strip() 
            for line in expected_config.splitlines() 
            if line.strip() and not line.strip().startswith('!')
        ]
        
        for expected_line in expected_lines[:10]:  # Check first 10 important lines
            if expected_line not in current_config:
                logger.warning(f"Validation failed: missing line '{expected_line}'")
                return False
        
        logger.info(f"Remediation validated successfully for {device}")
        return True
