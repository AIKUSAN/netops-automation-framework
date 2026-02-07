"""
NetOps Automation Framework - FastAPI Application
Main entry point for the REST API server
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Optional, List
import logging
from datetime import datetime

from app.core.drift_detector import DriftDetector
from app.core.remediation_engine import RemediationEngine
from app.ai.gemini_analyzer import GeminiAnalyzer
from app.ai.claude_explainer import ClaudeExplainer
from app.utils.logger import setup_logger

# Initialize logging
logger = setup_logger(__name__)

# Create FastAPI app
app = FastAPI(
    title="NetOps Automation Framework",
    description="AI-powered network automation with drift detection and auto-remediation",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic Models
class DriftCheckRequest(BaseModel):
    device: str = Field(..., description="Device hostname or IP")
    group: Optional[str] = Field(None, description="Device group name")
    check_all: bool = Field(False, description="Check all devices")

class RemediationRequest(BaseModel):
    device: str = Field(..., description="Device to remediate")
    dry_run: bool = Field(True, description="Preview changes without applying")
    force: bool = Field(False, description="Skip confirmation prompts")
    backup: bool = Field(True, description="Backup config before changes")

class AIAnalysisRequest(BaseModel):
    config_diff: str = Field(..., description="Configuration diff to analyze")
    device_type: str = Field(..., description="Device platform (cisco_ios, juniper, etc)")
    use_model: str = Field("gemini", description="AI model: gemini or claude")

class WebhookPayload(BaseModel):
    repository: str
    branch: str
    commit_sha: str
    author: str
    message: str
    files_changed: List[str]

# Health Check
@app.get("/health")
async def health_check():
    """System health status"""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "version": "1.0.0",
        "services": {
            "api": "up",
            "redis": "up",  # TODO: Add actual health checks
            "database": "up"
        }
    }

# Drift Detection
@app.post("/api/v1/drift/check")
async def check_drift(request: DriftCheckRequest, background_tasks: BackgroundTasks):
    """
    Check configuration drift against golden templates
    
    - **device**: Single device hostname
    - **group**: Check all devices in group
    - **check_all**: Check entire inventory
    """
    try:
        detector = DriftDetector()
        
        if request.check_all:
            result = await detector.check_all_devices()
        elif request.group:
            result = await detector.check_device_group(request.group)
        else:
            result = await detector.check_single_device(request.device)
        
        logger.info(f"Drift check completed for {request.device or request.group or 'all'}")
        
        return {
            "status": "success",
            "timestamp": datetime.utcnow().isoformat(),
            "devices_checked": result.get("devices_checked", 1),
            "drifts_detected": result.get("drifts_detected", 0),
            "results": result.get("details", [])
        }
    
    except Exception as e:
        logger.error(f"Drift check failed: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# Auto-Remediation
@app.post("/api/v1/remediate")
async def remediate_device(request: RemediationRequest):
    """
    Remediate configuration drift
    
    - **device**: Target device hostname
    - **dry_run**: Preview changes only (default: true)
    - **force**: Skip approval prompts
    - **backup**: Create backup before changes
    """
    try:
        engine = RemediationEngine()
        
        result = await engine.remediate(
            device=request.device,
            dry_run=request.dry_run,
            force=request.force,
            backup=request.backup
        )
        
        if request.dry_run:
            logger.info(f"Dry-run remediation for {request.device}")
            return {
                "status": "preview",
                "message": "Dry-run completed - no changes applied",
                "changes_preview": result.get("diff", ""),
                "commands": result.get("commands", [])
            }
        else:
            logger.info(f"Remediation applied to {request.device}")
            return {
                "status": "applied",
                "message": "Remediation successful",
                "backup_file": result.get("backup_file", ""),
                "changes_applied": result.get("changes", []),
                "duration_seconds": result.get("duration", 0)
            }
    
    except Exception as e:
        logger.error(f"Remediation failed for {request.device}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# AI-Powered Analysis
@app.post("/api/v1/ai/analyze")
async def analyze_config_with_ai(request: AIAnalysisRequest):
    """
    Analyze configuration changes using AI (Gemini or Claude)
    
    - **config_diff**: Configuration diff to analyze
    - **device_type**: Platform (cisco_ios, juniper_junos, arista_eos)
    - **use_model**: gemini (default) or claude
    """
    try:
        if request.use_model == "gemini":
            analyzer = GeminiAnalyzer()
            analysis = await analyzer.analyze_config_diff(
                diff=request.config_diff,
                device_type=request.device_type
            )
        elif request.use_model == "claude":
            explainer = ClaudeExplainer()
            analysis = await explainer.explain_changes(
                diff=request.config_diff,
                platform=request.device_type
            )
        else:
            raise HTTPException(status_code=400, detail="Invalid model. Use 'gemini' or 'claude'")
        
        logger.info(f"AI analysis completed using {request.use_model}")
        
        return {
            "status": "success",
            "model_used": request.use_model,
            "analysis": analysis.get("summary", ""),
            "recommendations": analysis.get("recommendations", []),
            "risk_level": analysis.get("risk_level", "low"),
            "impacted_features": analysis.get("features", [])
        }
    
    except Exception as e:
        logger.error(f"AI analysis failed: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# Git Webhook Handler
@app.post("/webhook/config-change")
async def handle_git_webhook(payload: WebhookPayload, background_tasks: BackgroundTasks):
    """
    Git webhook for automated drift detection on config changes
    
    Triggered when golden templates are updated in Git
    """
    try:
        logger.info(f"Webhook received: {payload.repository} - {payload.commit_sha[:7]}")
        
        # Validate webhook (TODO: Add signature verification)
        
        # Trigger drift detection in background
        background_tasks.add_task(
            trigger_drift_detection,
            repository=payload.repository,
            commit_sha=payload.commit_sha,
            files_changed=payload.files_changed
        )
        
        return {
            "status": "accepted",
            "message": "Drift detection queued",
            "commit": payload.commit_sha[:7]
        }
    
    except Exception as e:
        logger.error(f"Webhook processing failed: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# Background task for webhook
async def trigger_drift_detection(repository: str, commit_sha: str, files_changed: List[str]):
    """Background task triggered by Git webhook"""
    logger.info(f"Starting drift detection for commit {commit_sha[:7]}")
    
    detector = DriftDetector()
    
    # Determine affected devices from changed files
    affected_devices = detector.map_files_to_devices(files_changed)
    
    for device in affected_devices:
        result = await detector.check_single_device(device)
        
        if result.get("drift_detected"):
            logger.warning(f"Drift detected on {device} after commit {commit_sha[:7]}")
            # TODO: Send notification via Slack/Teams

# Startup event
@app.on_event("startup")
async def startup_event():
    """Initialize services on startup"""
    logger.info("NetOps Automation Framework starting up...")
    # TODO: Initialize Redis connection pool
    # TODO: Warm up AI model connections

# Shutdown event
@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    logger.info("NetOps Automation Framework shutting down...")
    # TODO: Close database connections
    # TODO: Flush pending tasks

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )
