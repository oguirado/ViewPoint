#!/usr/bin/env python3
import sys, os, json, hashlib, time
import jsonschema
import tiktoken

enc = tiktoken.get_encoding("o200k_base")

schema_path = "/home/OPERATOR/Documentos/AarnesPrompts/00_PACK_INICIO_CONVERSACION/CONTRATOS/schema.predigest_briefing.json"
with open(schema_path, "r", encoding="utf-8") as f:
    schema = json.load(f)

print("Schema loaded successfully.")
