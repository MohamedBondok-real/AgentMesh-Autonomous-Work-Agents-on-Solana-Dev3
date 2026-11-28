import asyncio,json
from fastapi import FastAPI,Depends,HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from .config import settings, active_llm_provider
from .db import Base,engine,get_db,SessionLocal
from .models import Task
from .schemas import TaskCreate
from .agents.graph import build_graph
Base.metadata.create_all(bind=engine)
app=FastAPI(title="AgentMesh API",version="1.0.0")
app.add_middleware(CORSMiddleware,allow_origins=[x.strip() for x in settings.cors_origins.split(",") if x.strip()],allow_credentials=True,allow_methods=["GET","POST","OPTIONS"],allow_headers=["*"])
def view(t):return {"id":t.id,"title":t.title,"description":t.description,"creator_wallet":t.creator_wallet,"assigned_agent":t.assigned_agent,"budget":t.budget,"status":t.status,"result_hash":t.result_hash,"created_at":t.created_at.isoformat() if t.created_at else None}
@app.get("/api/health")
def health():
    provider = active_llm_provider()
    return {
        "status":"ok",
        "llm_configured":provider is not None,
        "llm_provider":provider or "not_configured",
        "gemini_configured":bool(settings.google_api_key or settings.gemini_api_key),
        "openai_configured":bool(settings.openai_api_key),
        "firecrawl_configured":bool(settings.firecrawl_api_key),
        "database_persistent":settings.database_url.startswith(("postgres://","postgresql://","postgresql+")),
        "network":"devnet"
    }
@app.post("/api/tasks")
def create(payload:TaskCreate,db:Session=Depends(get_db)):
    t=Task(**payload.model_dump());db.add(t);db.commit();db.refresh(t);return view(t)
@app.get("/api/tasks")
def listing(db:Session=Depends(get_db)):return [view(t) for t in db.query(Task).order_by(Task.created_at.desc()).limit(100).all()]
@app.get("/api/tasks/{task_id}")
def detail(task_id:str,db:Session=Depends(get_db)):
    t=db.get(Task,task_id)
    if not t:raise HTTPException(404,"Task not found")
    return {**view(t),"events":t.events,"evidence":t.evidence}
@app.post("/api/tasks/{task_id}/execute")
async def execute(task_id:str,db:Session=Depends(get_db)):
    t=db.get(Task,task_id)
    if not t:raise HTTPException(404,"Task not found")
    if t.status in {"executing","result_ready"}:raise HTTPException(409,"Task already running or completed")
    provider=active_llm_provider()
    if not provider or not settings.firecrawl_api_key:
        raise HTTPException(503,"Configure a supported LLM provider (GOOGLE_API_KEY or OPENAI_API_KEY) and FIRECRAWL_API_KEY.")
    t.status="executing";t.events=[{"stage":"orchestrator","detail":f"Workflow accepted; LLM provider: {provider}"}];db.commit()
    try:
        result=await build_graph().ainvoke({"task_id":t.id,"request":t.description,"events":t.events},config={"recursion_limit":settings.max_workflow_steps})
        t.report=result["report"];t.result_hash=result["result_hash"];t.evidence=result["sources"];t.events=result["events"];t.status="result_ready";db.commit();db.refresh(t)
        return {**view(t),"events":t.events}
    except Exception as e:
        t.status="failed";t.events=[*(t.events or []),{"stage":"error","detail":str(e)[:400]}];db.commit()
        raise HTTPException(502,f"Workflow failed: {str(e)[:250]}")
@app.get("/api/tasks/{task_id}/result")
def result(task_id:str,db:Session=Depends(get_db)):
    t=db.get(Task,task_id)
    if not t:raise HTTPException(404,"Task not found")
    if not t.report:raise HTTPException(404,"Result not ready")
    return {"report":t.report,"result_hash":t.result_hash,"evidence":t.evidence,"verification_note":"SHA-256 proves byte integrity only, not factual correctness."}
@app.get("/api/tasks/{task_id}/events")
async def events(task_id:str):
    async def stream():
        last=None
        for _ in range(60):
            with SessionLocal() as db:
                t=db.get(Task,task_id)
                if not t:yield "event: error\ndata: Task not found\n\n";return
                data=json.dumps({"status":t.status,"events":t.events})
                if data!=last:yield f"data: {data}\n\n";last=data
                if t.status in {"result_ready","failed"}:return
            await asyncio.sleep(1)
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
