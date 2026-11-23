from sqlalchemy import Column, DateTime, ForeignKey, Integer, Index

from database import Base


class MoodleActivityCompletion(Base):
    __tablename__ = "moodle_activity_completions"
    __table_args__ = (Index("ix_moodle_activity_completions_time", "completed_at", "user_id"),)

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    activity_id = Column(Integer, primary_key=True)
    completed_at = Column(DateTime(timezone=True), primary_key=True)
