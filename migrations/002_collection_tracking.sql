ALTER TABLE offers ADD COLUMN status TEXT NOT NULL DEFAULT 'active';
ALTER TABLE runs ADD COLUMN tracking_complete INTEGER NOT NULL DEFAULT 0;

CREATE TABLE run_offers (
  run_id INTEGER NOT NULL,
  offer_id TEXT NOT NULL,
  PRIMARY KEY (run_id, offer_id),
  FOREIGN KEY (run_id) REFERENCES runs(id),
  FOREIGN KEY (offer_id) REFERENCES offers(id)
);

CREATE INDEX run_offers_offer_id_idx ON run_offers (offer_id, run_id);
