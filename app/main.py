from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.routes import router as api_router

# Validate environment settings on startup
settings.validate()

app = FastAPI(
    title=settings.APP_NAME,
    description="AI-powered fundamental equity research and live market intelligence platform",
    version="1.0.0"
)

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files and setup Jinja2 template renderer
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Include API routes
app.include_router(api_router, prefix="/api")

@app.get("/")
def serve_dashboard(request: Request):
    """Renders the main equity research dashboard."""
    # The fix: Pass request as a top-level kwarg to TemplateResponse
    return templates.TemplateResponse(
        request=request, 
        name="index.html", 
        context={"title": settings.APP_NAME}
    )