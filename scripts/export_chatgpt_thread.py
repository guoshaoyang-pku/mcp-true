#!/usr/bin/env python3
"""Extract one exact conversation from a locally downloaded ChatGPT data export."""
import argparse
import json
import os
from pathlib import Path
from zipfile import ZipFile


def pick(records, thread_id):
    if not isinstance(records,list):
        raise ValueError("expected a conversations.json array")
    records=[x for x in records if isinstance(x,dict) and
        thread_id in (x.get("id"),x.get("conversation_id"))]
    if len(records)!=1:
        raise ValueError(f"expected exactly one matching conversation; found {len(records)}")
    item=records[0]
    if not isinstance(item.get("mapping"),dict):
        raise ValueError("missing message mapping")
    return item


def counts(item):
    mapping=item["mapping"]
    node=item.get("current_node")
    active=set()
    while node in mapping:
        if node in active:
            raise ValueError("loop in active branch")
        active.add(node)
        node=mapping[node].get("parent")
    if node is not None:
        raise ValueError("missing parent in active branch")
    return {"all_nodes":len(mapping),"nodes_in_active_branch":len(active),
            "message_nodes":sum(isinstance(x.get("message"),dict) for x in mapping.values())}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True)
    p.add_argument("--id",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if not a.id.strip():
        p.error("provide an exact nonempty conversation ID")
    if a.input.suffix.lower()==".zip":
        with ZipFile(a.input) as z, z.open("conversations.json") as f:
            item=pick(json.load(f),a.id)
    else:
        with a.input.open(encoding="utf-8") as f:
            item=pick(json.load(f),a.id)
    stats=counts(item)
    # Exclusive and private: never overwrite an existing export.
    fd=os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump(item,f,ensure_ascii=False,indent=2)
    print(json.dumps(stats))
if __name__=="__main__": main()
