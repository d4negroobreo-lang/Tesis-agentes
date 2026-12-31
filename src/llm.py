# -*- coding: utf-8 -*-
"""Cliente de IA gratuita: Google Gemini (free tier) o Groq (free tier).
Si no hay clave, el sistema funciona en 'modo datos' (sin análisis IA)."""
import os
import re
import json
import time

import requests


def _parse_json(texto: str):
    if not texto:
        return None
    t = texto.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        pass
    i, j = t.find("{"), t.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(t[i:j + 1])
        except Exception:
            return None
    return None


class LLM:
    def __init__(self, cfg: dict):
        self.cfg = cfg or {}
        self.gemini_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        self.groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
        prov = (self.cfg.get("proveedor_ia") or "auto").lower()
        if prov == "auto":
            self.provider = "gemini" if self.gemini_key else ("groq" if self.groq_key else "ninguno")
        elif prov == "gemini" and self.gemini_key:
            self.provider = "gemini"
        elif prov == "groq" and self.groq_key:
            self.provider = "groq"
        else:
            self.provider = "ninguno"
        self.modelos_gemini = self.cfg.get("modelos_gemini") or ["gemini-2.5-flash-lite", "gemini-2.5-flash"]
        self.modelos_groq = self.cfg.get("modelos_groq") or ["llama-3.3-70b-versatile"]
        self.pausa = float(self.cfg.get("pausa_entre_llamadas_s", 5))
        self.reintentos = int(self.cfg.get("max_reintentos", 4))
        self.uso = {"llamadas": 0, "errores": 0}
        self._ultima = 0.0

    def disponible(self) -> bool:
        return self.provider != "ninguno"

    def _espera(self):
        dt = time.time() - self._ultima
        if dt < self.pausa:
            time.sleep(self.pausa - dt)
        self._ultima = time.time()

    # ------------------------------------------------------------ Gemini
    def _gemini(self, modelo, system, user, max_tokens):
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
               f"?key={self.gemini_key}")
        gen = {"temperature": 0.25, "maxOutputTokens": int(max_tokens)}
        if "2.5" in modelo:
            gen["thinkingConfig"] = {"thinkingBudget": 0}
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": dict(gen, responseMimeType="application/json"),
        }
        r = requests.post(url, json=body, timeout=180)
        if r.status_code == 400 and "thinkingConfig" in gen:
            # algunos modelos no aceptan thinkingConfig: reintentar sin él
            gen2 = {k: v for k, v in gen.items() if k != "thinkingConfig"}
            body["generationConfig"] = dict(gen2, responseMimeType="application/json")
            r = requests.post(url, json=body, timeout=180)
        if r.status_code == 429:
            raise RuntimeError("rate_limit")
        if r.status_code >= 400:
            raise RuntimeError(f"http_{r.status_code}: {r.text[:200]}")
        d = r.json()
        try:
            return d["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            return None

    # ------------------------------------------------------------ Groq
    def _groq(self, modelo, system, user, max_tokens):
        url = "https://api.groq.com/openai/v1/chat/completions"
        body = {
            "model": modelo,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.25,
            "max_tokens": int(max_tokens),
            "response_format": {"type": "json_object"},
        }
        r = requests.post(url, json=body, headers={"Authorization": f"Bearer {self.groq_key}"}, timeout=180)
        if r.status_code == 429:
            raise RuntimeError("rate_limit")
        if r.status_code >= 400:
            raise RuntimeError(f"http_{r.status_code}: {r.text[:200]}")
        d = r.json()
        try:
            return d["choices"][0]["message"]["content"]
        except Exception:
            return None

    # ------------------------------------------------------------ API
    def generar_json(self, system: str, user: str, max_tokens: int = 4000):
        if not self.disponible():
            return None
        modelos = self.modelos_gemini if self.provider == "gemini" else self.modelos_groq
        for modelo in modelos:
            for intento in range(self.reintentos):
                self._espera()
                try:
                    self.uso["llamadas"] += 1
                    if self.provider == "gemini":
                        texto = self._gemini(modelo, system, user, max_tokens)
                    else:
                        texto = self._groq(modelo, system, user, max_tokens)
                    out = _parse_json(texto or "")
                    if out is not None:
                        return out
                    # respuesta vacía o no-JSON: reintentar
                except RuntimeError as e:
                    msg = str(e)
                    if "rate_limit" in msg:
                        time.sleep(20 + 20 * intento)
                        continue
                    if "http_404" in msg or "not found" in msg.lower() or "not supported" in msg.lower():
                        break  # probar siguiente modelo
                    time.sleep(5 + 5 * intento)
                    continue
                except Exception:
                    time.sleep(5 + 5 * intento)
                    continue
            # siguiente modelo
        self.uso["errores"] += 1
        return None
