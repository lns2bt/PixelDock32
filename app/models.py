from sqlalchemy import Boolean, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AdminCredential(Base):
    __tablename__ = "admin_credentials"

    username: Mapped[str] = mapped_column(String, primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(60))
    session_version: Mapped[str] = mapped_column(String(32))


class ModuleConfig(Base):
    __tablename__ = "module_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    key: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=10)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)


class DisplayPreference(Base):
    __tablename__ = "display_preferences"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[int] = mapped_column(Integer)


class ConnectSettings(Base):
    __tablename__ = "connect_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    blackout: Mapped[bool] = mapped_column(Boolean, default=True)
    pairing_digest = mapped_column(String(64), nullable=True)
    pairing_until = mapped_column(Integer, nullable=True)
    pairing_name = mapped_column(String(64), nullable=True)


class ConnectDevice(Base):
    __tablename__ = "connect_devices"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    last_seen: Mapped[int] = mapped_column(Integer)
    sleep_until = mapped_column(Integer, nullable=True)


class TimeStagePreference(Base):
    __tablename__ = "time_stage_preferences"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
