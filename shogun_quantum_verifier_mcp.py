"""Servidor MCP de SHŌGUN QUANTUM AI: verificación independiente de circuitos para agentes de IA."""
from mcp.server.mcpserver import MCPServer
import shogun_quantum_verifier as V

mcp = MCPServer("shogun-verificador-cuantico")

@mcp.tool()
def verificar_equivalencia(circuito_a: str, circuito_b: str, ignorar_fase_global: bool = True) -> dict:
    """Comprueba si dos circuitos OpenQASM (2 o 3) son equivalentes: exacto hasta 10 cúbits, reversibles hasta 2000 (prueba exacta hasta 20), por muestreo hasta 22. Lee 'veredicto' (equivalentes / distintos / inconcluso) y 'certificado'. Si son distintos, devuelve un contraejemplo."""
    return V.verificar(circuito_a, circuito_b, ignorar_fase_global)

@mcp.tool()
def contar_recursos(circuito: str) -> dict:
    """Cuenta cúbits, profundidad, puertas, puertas de 2 cúbits y puertas T de un circuito OpenQASM."""
    return V.recursos(circuito)

@mcp.tool()
def verificar_optimizacion(original: str, optimizado: str) -> dict:
    """Confirma que un circuito optimizado hace lo mismo que el original y mide cuánto mejora (puertas, 2 cúbits, T, profundidad)."""
    return V.verificar_optimizacion(original, optimizado)

def main():
    mcp.run()


if __name__ == "__main__":
    main()
