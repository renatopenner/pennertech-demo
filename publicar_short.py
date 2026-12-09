#!/usr/bin/env python3
"""publicar_short.py — publica Short na YouTube Data API v3 sem abrir navegador.

Usa o token OAuth do canal de física (refresh token em arquivo, nunca no repositório).

Uso:
    python publicar_short.py --check
    python publicar_short.py --video out/x.mp4 --titulo "..." --descricao "..." --capa capas/x.png
    python publicar_short.py --video out/x.mp4 --titulo "..." --descricao "..." --privacidade public

Regras embutidas deste canal:
  - recusa descrição com link/URL (link = identidade; ver README do canal, seção 5);
  - `madeForKids=false` sempre;
  - privacidade padrão `private` — publicar é ato explícito.

Requer apenas biblioteca padrão (urllib). ffprobe é opcional, só para conferir dimensão.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

CANAL_ESPERADO = "UCK61zIN_W9r13U5hDoy-k6g"
TOKEN_PADRAO = os.path.expanduser("~/.config/youtube/token_fisicadetododia.json")
CATEGORIA = "28"  # Science & Technology

try:  # console do Windows abre em cp850 e estraga acento na saída
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def carregar(caminho: str) -> dict:
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def salvar(caminho: str, dados: dict) -> None:
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)


def acesso(token_path: str) -> str:
    """Troca o refresh token por access token novo."""
    cfg = carregar(token_path)
    if not cfg.get("refresh_token"):
        sys.exit("ERRO: token sem refresh_token. Reautorize (ver credenciais-e-publicacao).")
    corpo = urllib.parse.urlencode({
        "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "refresh_token": cfg["refresh_token"],
        "grant_type": "refresh_token",
    }).encode()
    try:
        r = json.loads(urllib.request.urlopen(
            "https://oauth2.googleapis.com/token", corpo, timeout=30).read())
    except urllib.error.HTTPError as e:
        sys.exit(f"ERRO ao renovar token ({e.code}): {e.read()[:200]!r}\n"
                 "Se for invalid_grant, o refresh token expirou — reautorize o canal.")
    cfg["token"] = cfg["access_token"] = r["access_token"]
    cfg["expires_in"] = r.get("expires_in")
    salvar(token_path, cfg)
    return r["access_token"]


def api_get(url: str, tok: str) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def checar(tok: str) -> dict:
    d = api_get("https://www.googleapis.com/youtube/v3/channels"
                "?part=id,snippet,statistics&mine=true", tok)
    itens = d.get("items") or []
    if not itens:
        sys.exit("ERRO: token não enxerga nenhum canal.")
    it = itens[0]
    ok = it["id"] == CANAL_ESPERADO
    print(f"Canal : {it['snippet']['title']}")
    print(f"ID    : {it['id']}  ({'CORRETO' if ok else 'ERRADO! esperado ' + CANAL_ESPERADO})")
    st = it.get("statistics", {})
    print(f"Métricas: {st.get('videoCount', '?')} vídeos · "
          f"{st.get('subscriberCount', '?')} inscritos · {st.get('viewCount', '?')} views")
    if not ok:
        sys.exit("ERRO: token é de outro canal. Não publicar.")
    return it


def validar_descricao(desc: str) -> None:
    baixo = desc.lower()
    proibidos = ("http://", "https://", "www.", ".com.br", ".com/", "wa.me", "bit.ly")
    achado = [p for p in proibidos if p in baixo]
    if achado:
        sys.exit(f"ERRO: descrição contém link ({', '.join(achado)}). "
                 "Este canal não leva link — ver README, seção 5.")


def normalizar_agendamento(quando: str) -> str:
    """Converte '2026-12-10T18:00:00-03:00' no carimbo UTC que a API exige."""
    from datetime import datetime, timezone
    try:
        dt = datetime.fromisoformat(quando)
    except ValueError:
        sys.exit(f"ERRO: data invalida: {quando!r}. Use 2026-12-10T18:00:00-03:00")
    if dt.tzinfo is None:
        sys.exit("ERRO: informe o fuso na data (ex.: -03:00), senao o horario sai errado.")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def enviar(tok: str, video: str, titulo: str, descricao: str,
           privacidade: str, capa: str | None, agendar: str | None = None) -> str:
    tamanho = os.path.getsize(video)
    status = {
        "privacyStatus": privacidade,
        "selfDeclaredMadeForKids": False,
    }
    if agendar:
        # agendar exige private + publishAt; a API publica sozinha na hora marcada
        status["privacyStatus"] = "private"
        status["publishAt"] = normalizar_agendamento(agendar)
    meta = {
        "snippet": {
            "title": titulo[:100],
            "description": descricao[:4900],
            "categoryId": CATEGORIA,
            "defaultLanguage": "pt-BR",
            "defaultAudioLanguage": "pt-BR",
        },
        "status": status,
    }
    inicio = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=json.dumps(meta).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + tok,
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(tamanho),
            "X-Upload-Content-Type": "video/mp4",
        },
        method="POST",
    )
    resp = urllib.request.urlopen(inicio, timeout=60)
    url_upload = resp.headers["Location"]

    with open(video, "rb") as f:
        dados = f.read()
    print(f"enviando {tamanho/1024/1024:.1f} MB ...")
    up = urllib.request.Request(url_upload, data=dados, method="PUT", headers={
        "Content-Type": "video/mp4", "Content-Length": str(tamanho)})
    r = json.loads(urllib.request.urlopen(up, timeout=600).read())
    vid = r["id"]
    print(f"video_id: {vid}  ({r.get('status', {}).get('uploadStatus')})")

    if capa:
        with open(capa, "rb") as f:
            img = f.read()
        # ATENÇÃO: o endpoint de UPLOAD é /upload/youtube/v3/thumbnails/set.
        # Sem o /upload/ a API responde 400 "mediaBodyRequired" (o corpo é ignorado).
        req = urllib.request.Request(
            f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
            data=img, method="POST",
            headers={"Authorization": "Bearer " + tok, "Content-Type": "image/png"})
        try:
            urllib.request.urlopen(req, timeout=120).read()
            print("capa   : aplicada")
        except urllib.error.HTTPError as e:
            print(f"capa   : falhou ({e.code}) {e.read()[:160]!r}")
    return vid


def main() -> None:
    ap = argparse.ArgumentParser(description="Publica Short no canal de física.")
    ap.add_argument("--token", default=TOKEN_PADRAO)
    ap.add_argument("--check", action="store_true", help="só valida token e canal")
    ap.add_argument("--video")
    ap.add_argument("--titulo")
    ap.add_argument("--descricao", default="")
    ap.add_argument("--capa")
    ap.add_argument("--privacidade", choices=["private", "unlisted", "public"], default="private")
    ap.add_argument("--agendar", help="publica sozinho no horario: 2026-12-10T18:00:00-03:00")
    a = ap.parse_args()

    tok = acesso(a.token)
    checar(tok)
    if a.check:
        return
    if not (a.video and a.titulo):
        sys.exit("ERRO: informe --video e --titulo (ou use --check).")
    validar_descricao(a.descricao)
    vid = enviar(tok, a.video, a.titulo, a.descricao, a.privacidade, a.capa, a.agendar)
    print(f"ok: https://youtube.com/shorts/{vid}"
          + (f"  (agendado para {a.agendar})" if a.agendar else ""))


if __name__ == "__main__":
    main()
