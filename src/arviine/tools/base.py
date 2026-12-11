"""Base class for all Arviine desktop tools."""

from abc import ABC, abstractmethod
from typing import Any, Dict


class BaseTool(ABC):
    """Kelas dasar untuk setiap tool Arviine.

    Setiap tool wajib mendefinisikan name, description, parameters schema (JSON Schema
    dengan additionalProperties=False), risk_level, dan metode execute().
    """

    def __init__(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        risk_level: str = "safe",
        timeout_s: float = 15.0,
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.risk_level = risk_level
        self.timeout_s = timeout_s

        # Pastikan schema selalu memiliki additionalProperties: False sesuai kendala S3
        if "additionalProperties" not in self.parameters:
            self.parameters["additionalProperties"] = False

    @abstractmethod
    async def execute(self, **kwargs: Any) -> Any:
        """Eksekusi handler tool dan kembalikan data terstruktur."""
        pass

    def to_openai_schema(self) -> Dict[str, Any]:
        """Konversi ke format skema OpenAI function calling."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }
