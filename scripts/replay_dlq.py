"""Replay messages from the dead_letter_queue after the cause was fixed.

Reads DLQ records (schemas/dlq_record.schema.json) and sends each original payload
back to its source topic (or --topic). The validator checks it again: still-invalid
events return to the DLQ with a fresh reason, so nothing is lost either way.

    python scripts/replay_dlq.py --dry-run              # show what would be replayed
    python scripts/replay_dlq.py --reason invalid_json  # only records with this reason
    python scripts/replay_dlq.py --topic sql_queries --max 100

Uses its own consumer group, so running it never moves the validator's offsets.
"""
import argparse
import json
import sys
import uuid

from confluent_kafka import Consumer

from sql_agent.events import settings
from sql_agent.events.producer import EventProducer


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--topic", help="send to this topic instead of each record's source_topic")
    p.add_argument("--reason", help="only replay records whose reasons contain this text")
    p.add_argument("--max", type=int, default=None)
    p.add_argument("--idle", type=float, default=5.0, help="stop after N seconds without messages")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args(argv)

    consumer = Consumer({
        "bootstrap.servers": settings.BOOTSTRAP_SERVERS,
        "group.id": f"dlq-replay-{uuid.uuid4().hex[:8]}",
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    })
    consumer.subscribe([settings.TOPIC_DLQ])
    producer = None if args.dry_run else EventProducer()
    seen = replayed = 0
    idle = 0.0
    try:
        while args.max is None or replayed < args.max:
            msg = consumer.poll(1.0)
            if msg is None:
                idle += 1.0
                if idle >= args.idle:
                    break
                continue
            idle = 0.0
            if msg.error():
                continue
            seen += 1
            record = json.loads(msg.value())
            if args.reason and not any(args.reason in r for r in record.get("reasons", [])):
                continue
            target = args.topic or record.get("source_topic") or settings.TOPIC_RAW
            print(f"{'would replay' if args.dry_run else 'replay'} -> {target}: {record['reasons']}")
            if producer:
                producer.send_raw(target, record["original_payload"].encode("utf-8"), key=msg.key())
            replayed += 1
    finally:
        if producer:
            producer.flush()
        consumer.close()
    print(f"DLQ records read: {seen}, replayed: {replayed}{' (dry run)' if args.dry_run else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
