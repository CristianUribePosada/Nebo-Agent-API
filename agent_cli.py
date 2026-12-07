import sys
from agent_core import MODEL_ID, crear_chat, preguntar_agente


def main() -> None:
    """Inicia el bucle interactivo CLI de nebo-agent usando agent_core."""
    try:
        chat = crear_chat()
    except ValueError as e:
        print(f"Error de configuración: {e}")
        sys.exit(1)

    print("=== Nebo Agent (Asistente de Estudio) ===")
    print(f"Modelo: {MODEL_ID}")
    print("Escribe 'salir' o 'exit' para terminar.\n")

    while True:
        try:
            user_input = input("Tú: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSaliendo...")
            break

        if not user_input:
            continue
        if user_input.lower() in ("salir", "exit"):
            print("¡Hasta luego!")
            break

        try:
            resultado = preguntar_agente(
                pregunta=user_input,
                chat=chat,
                on_step=print,
            )
            print(f"\nNebo: {resultado['respuesta']}\n")
        except RuntimeError as e:
            print(f"\n{e}\n")
        except Exception as e:
            print(f"\nError inesperado: {e}\n")


if __name__ == "__main__":
    main()
