"""Configuración del modelo: proveedor, traducción de ids y errores, sin llamar a la red."""

import pytest

from validacion.modelo import (
    ErrorConfiguracion,
    cargar_config,
    crear_llm,
    id_openrouter,
    id_para_proveedor,
    proveedor_inferencia,
    resolver_proveedor,
)


class TestResolverProveedor:
    @pytest.mark.parametrize(
        ("pedido", "a", "o", "esperado"),
        [
            ("auto", "sk-a", "", "anthropic"),
            ("auto", "sk-a", "sk-o", "anthropic"),  # con las dos, manda Anthropic
            ("auto", "", "sk-o", "openrouter"),
            ("auto", "", "", "anthropic"),  # sin claves: crear_llm dirá cuál falta
            (None, "", "sk-o", "openrouter"),
            ("  OpenRouter ", "sk-a", "", "openrouter"),  # explícito gana aunque falte su clave
            ("anthropic", "", "sk-o", "anthropic"),
        ],
    )
    def test_resolucion(self, pedido, a, o, esperado):
        assert resolver_proveedor(pedido, a, o) == esperado

    def test_valor_invalido(self):
        with pytest.raises(ErrorConfiguracion, match="PROVEEDOR_LLM"):
            resolver_proveedor("openai", "", "")


class TestIdOpenRouter:
    @pytest.mark.parametrize(
        ("anthropic", "openrouter"),
        [
            ("claude-haiku-5-5", "anthropic/claude-haiku-5.5"),
            ("claude-sonnet-5-5", "anthropic/claude-sonnet-5.5"),
            ("claude-opus-5-5", "anthropic/claude-opus-5.5"),
            ("claude-opus-5", "anthropic/claude-opus-5"),
            ("anthropic/claude-haiku-5.5", "anthropic/claude-haiku-5.5"),  # ya traducido
        ],
    )
    def test_traduccion(self, anthropic, openrouter):
        assert id_openrouter(anthropic) == openrouter

    def test_id_desconocido(self):
        with pytest.raises(ErrorConfiguracion, match="gpt-5"):
            id_openrouter("gpt-5")

    def test_segun_proveedor(self):
        assert id_para_proveedor("claude-haiku-5-5", "anthropic") == "claude-haiku-5-5"
        assert id_para_proveedor("claude-haiku-5-5", "openrouter") == "anthropic/claude-haiku-5.5"


class TestCargarConfig:
    def test_valores_por_defecto(self):
        c = cargar_config({"ANTHROPIC_API_KEY": "sk-a"})
        assert (c.proveedor, c.modelo, c.modelo_alt, c.modelo_juez) == (
            "anthropic",
            "claude-haiku-5-5",
            "claude-sonnet-5-5",
            "claude-opus-5-5",
        )
        assert (c.timeout_s, c.max_retries, c.esfuerzo) == (15.0, 1, "low")

    def test_la_clave_nunca_se_imprime(self):
        c = cargar_config({"OPENROUTER_API_KEY": "sk-or-secreta"})
        assert c.proveedor == "openrouter" and "sk-or-secreta" not in repr(c)

    @pytest.mark.parametrize(
        ("variable", "valor"),
        [
            ("LLM_ESFUERZO", "extremo"),
            ("LLM_TIMEOUT_S", "rápido"),
            ("LLM_TIMEOUT_S", "0"),
            ("LLM_MAX_RETRIES", "-1"),
        ],
    )
    def test_valores_invalidos(self, variable, valor):
        with pytest.raises(ErrorConfiguracion, match=variable):
            cargar_config({variable: valor})


class TestCrearLLM:
    def test_sin_ninguna_clave_dice_cual_falta(self):
        with pytest.raises(ErrorConfiguracion, match="ANTHROPIC_API_KEY"):
            crear_llm(config=cargar_config({}))

    def test_openrouter_explicito_sin_su_clave(self):
        with pytest.raises(ErrorConfiguracion, match="OPENROUTER_API_KEY"):
            crear_llm(config=cargar_config({"PROVEEDOR_LLM": "openrouter", "ANTHROPIC_API_KEY": "sk-a"}))

    def test_anthropic_crea_chat_anthropic_sin_llamar_a_la_red(self):
        llm = crear_llm(config=cargar_config({"ANTHROPIC_API_KEY": "sk-falsa", "LLM_TIMEOUT_S": "7"}))
        assert type(llm).__name__ == "ChatAnthropic" and llm.model == "claude-haiku-5-5"
        assert llm.default_request_timeout == 7 and llm.max_retries == 1

    def test_openrouter_crea_chat_openai_con_el_id_traducido(self):
        llm = crear_llm("claude-sonnet-5-5", cargar_config({"OPENROUTER_API_KEY": "sk-falsa"}))
        assert type(llm).__name__ == "ChatOpenAI"
        assert llm.model_name == "anthropic/claude-sonnet-5.5"
        assert str(llm.openai_api_base).startswith("https://openrouter.ai/api/v1")


def test_openrouter_solo_por_anthropic_sin_respaldo():
    """Control de dónde se procesan los datos: OpenRouter no puede caer a otro proveedor de inferencia."""
    llm = crear_llm(config=cargar_config({"OPENROUTER_API_KEY": "sk-falsa"}))
    assert llm.extra_body == {
        "provider": {"order": ["anthropic"], "allow_fallbacks": False, "require_parameters": True}
    }
    payload = llm._get_request_payload([("human", "hola")])
    assert payload["extra_body"]["provider"]["allow_fallbacks"] is False


@pytest.mark.parametrize(
    ("modelo", "proveedor"),
    [
        ("claude-haiku-5-5", "anthropic"),
        ("claude-sonnet-5-5", "anthropic"),
        ("qwen/qwen3.8-27b", "deepinfra"),
        ("nvidia/nemotron-3.5-super-vl", "deepinfra"),
    ],
)
def test_cada_modelo_va_por_su_proveedor_fijo_sin_respaldo(modelo, proveedor):
    llm = crear_llm(modelo, cargar_config({"OPENROUTER_API_KEY": "sk-falsa"}))
    cuerpo = llm._get_request_payload([("human", "hola")])["extra_body"]["provider"]
    assert cuerpo == {"order": [proveedor], "allow_fallbacks": False, "require_parameters": True}


def test_modelo_sin_proveedor_fijo_no_se_puede_usar():
    with pytest.raises(ErrorConfiguracion, match="configs/openrouter.yaml"):
        crear_llm("mistralai/otro-modelo", cargar_config({"OPENROUTER_API_KEY": "sk-falsa"}))


def test_la_coincidencia_exacta_gana_sobre_el_patron():
    mapa = {"anthropic/*": "anthropic", "anthropic/claude-haiku-5.5": "otro"}
    assert proveedor_inferencia("anthropic/claude-haiku-5.5", mapa) == "otro"
    assert proveedor_inferencia("anthropic/claude-sonnet-5.5", mapa) == "anthropic"


def test_el_proveedor_se_puede_cambiar_en_una_corrida_y_sigue_sin_respaldo():
    entorno = {"OPENROUTER_API_KEY": "sk-falsa", "OPENROUTER_PROVEEDOR": "together"}
    llm = crear_llm("qwen/qwen3.8-27b", cargar_config(entorno))
    assert llm.extra_body["provider"] == {
        "order": ["together"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }


def test_el_contexto_registra_el_proveedor_de_inferencia():
    from validacion.servicio import Contexto

    con_or = cargar_config({"OPENROUTER_API_KEY": "sk-falsa", "PROVEEDOR_LLM": "openrouter"})
    assert Contexto.desde_config(con_or).proveedor_inferencia == "anthropic"
    directo = cargar_config({"ANTHROPIC_API_KEY": "sk-falsa"})
    assert Contexto.desde_config(directo).proveedor_inferencia is None
