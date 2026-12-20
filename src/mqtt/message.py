import json
from datetime import datetime, timezone


class Message:
    def __init__(self, source, value, unit=None, topic=None, ts=None, req_id=None):
        self.topic = topic
        self.ts = ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.source = source
        self.value = value
        self.unit = unit
        self.req_id = req_id  # optionnel : pour ignorer les doublons QoS 1

    def to_json(self):
        d = {"ts": self.ts, "source": self.source, "value": self.value, "unit": self.unit}
        if self.req_id:
            d["req_id"] = self.req_id
        return json.dumps(d)

    @staticmethod
    def from_json(s, topic=None):
        d = json.loads(s)
        return Message(d["source"], d["value"], d.get("unit"), topic, d["ts"], d.get("req_id"))