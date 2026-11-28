from pydantic import BaseModel, Field
class TaskCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=20, max_length=12000)
    creator_wallet: str = Field(default="", max_length=64)
    assigned_agent: str = Field(default="", max_length=64)
    budget: str = Field(default="0", max_length=40)
