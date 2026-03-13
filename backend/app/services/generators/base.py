from abc import ABC, abstractmethod


class BaseGenerator(ABC):
    @abstractmethod
    def generate(self, template_path: str, data: dict, output_path: str) -> str:
        """Generate document from template + data, return output_path."""
        pass
