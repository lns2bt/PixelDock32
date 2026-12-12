from functools import lru_cache
from ipaddress import IPv4Interface, IPv4Network
import json
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "PixelDock32"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    connect_bind: str = ""
    connect_port: int = Field(default=8443, ge=1024, le=65535)
    connect_directory: str = "data/connect"

    secret_key: str = ""
    access_token_expire_minutes: int = 720
    admin_username: str = "admin"
    admin_password: str = ""

    database_url: str = "sqlite+aiosqlite:///./pixeldock32.db"

    tz: str = "Europe/Vienna"
    btc_network_api_url: str = "https://mempool.space/api"

    led_count: int = Field(default=256, ge=1)
    led_transport: str = "auto"
    led_pin: int = 18
    led_freq_hz: int = 800000
    led_dma: int = 10
    led_invert: bool = False
    led_brightness: int = 64
    led_channel: int = 0
    led_serial_port: str = "/dev/ttyACM0"
    led_serial_baudrate: int = 1000000
    led_serial_timeout: float = Field(default=0.02, gt=0, le=1)
    led_serial_write_timeout: float = Field(default=0.1, gt=0, le=2)
    led_serial_ack_timeout: float = Field(default=0.05, gt=0, le=2)
    led_serial_startup_delay: float = Field(default=2.0, ge=0, le=10)
    led_serial_reconnect_delay: float = Field(default=1.0, ge=0.1, le=30)

    panel_rows: int = 8
    panel_columns: int = 32
    chain_panels: int = 4
    panel_width: int = 8
    panel_height: int = 8
    data_starts_right: bool = True
    serpentine: bool = True
    first_pixel_offset: int = 0
    panel_order: Annotated[list[int], NoDecode] = Field(default_factory=lambda: [0, 1, 2, 3])
    panel_rotations: Annotated[list[int], NoDecode] = Field(default_factory=lambda: [0, 0, 0, 0])
    mapping_state_file: str = "mapping_state.json"

    btc_api_url: str = "https://api.coingecko.com/api/v3/simple/price"
    btc_block_height_api_url: str = "https://blockstream.info/api/blocks/tip/height"
    weather_api_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_lat: float = 47.2682
    weather_lon: float = 11.3923
    weather_postcode: str = "6020"
    weather_country: str = "AT"
    dht_enabled: bool = True
    dht_model: str = "DHT11"
    dht_gpio_pin: int = 4
    poll_dht_seconds: int = Field(default=15, ge=2)

    poll_btc_seconds: int = Field(default=60, ge=15)
    poll_weather_seconds: int = Field(default=300, ge=60)
    render_fps: int = Field(default=30, ge=1, le=60)
    # Perceptual output stage: 1.0 restores the previous linear output exactly.
    led_gamma: float = Field(default=2.2, ge=1.0, le=3.0)
    led_temporal_dither: bool = False
    asset_directory: str = "data/assets"

    @field_validator("connect_bind")
    @classmethod
    def private_interface(cls, value):
        if not value:
            return ""
        interface = IPv4Interface(value)
        networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")
        if not any(interface.network.subnet_of(IPv4Network(net)) for net in networks):
            raise ValueError("CONNECT_BIND requires a private IPv4 address and LAN prefix")
        return str(interface)

    @property
    def session_signing_configured(self) -> bool:
        return (
            self.secret_key.strip() not in {"", "change-me", "change-me-in-production"}
            and bool(self.admin_username.strip())
        )

    @property
    def authentication_configured(self) -> bool:
        return self.session_signing_configured and self.admin_password.strip() not in {"", "admin1234"}

    @model_validator(mode="after")
    def validate_uno_geometry(self):
        if self.led_transport in {"serial", "auto"}:
            geometry = (self.led_count, self.panel_rows, self.panel_columns, self.chain_panels, self.panel_width, self.panel_height)
            if geometry != (256, 8, 32, 4, 8, 8):
                raise ValueError("Uno firmware requires 256 LEDs arranged as four 8x8 panels (32x8)")
        return self


    @field_validator("led_transport", mode="before")
    @classmethod
    def validate_led_transport(cls, value):
        if value is None:
            return "auto"
        normalized = str(value).strip().lower()
        allowed = {"auto", "rpi", "serial", "mock"}
        if normalized not in allowed:
            raise ValueError(f"led_transport must be one of: {', '.join(sorted(allowed))}")
        return normalized

    @field_validator("panel_order", "panel_rotations", mode="before")
    @classmethod
    def parse_panel_list(cls, value):
        # Accept the documented CSV syntax as well as existing JSON arrays.
        if isinstance(value, str):
            if value.lstrip().startswith("["):
                return json.loads(value)
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
