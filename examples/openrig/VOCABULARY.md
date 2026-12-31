# Example vocabulary

OpenRig-specific properties use `https://example.org/openrig-pilot#` (prefix `ex:`). This is a non-normative identifier for this example only. It does not resolve to a vocabulary document and is not part of TOP Core. `example.org` is reserved for documentation (RFC 2606). If these terms are reused beyond this demonstration, they should move to a versioned namespace controlled by Scientix.ai Inc., outside the TOP base, with a documented version change.

This example uses vocabulary from The Ontology Project (TOP). Terms in the example namespace are specific to this example and are not part of TOP Core.

## Example namespace terms

| Term | Kind | Meaning |
|---|---|---|
| `ex:VersionSeries` | class | The version series of a versioned receipt log or status change. Replaces the undefined `top:VersionSeries`. Each member links to its series with `prov:specializationOf`. |
| `ex:sourceActorLabel` | property, string | The OpenRig seat label recorded on a queue transition. A declared label, not an authenticated identity. |
| `ex:actorIdentityStatus` | property, string | States that the actor label is a declared source label and is not authenticated. |
| `ex:sourceQueueId` | property, string | The OpenRig queue item id of a transition. A literal, not an entity link. |
| `ex:sourceCoreEntity` | property, IRI | The Antares Core entity that holds the source receipt. Corresponds to `prov:wasDerivedFrom`; the extension property is kept. |
| `ex:sourceCanonicalJSON` | property, string | The canonical JSON of the source queue transition, including its original `ts` string. |
| `ex:sourceEventKind` | property, string | The telemetry event kind or queue state, taken from the digest-covered metadata. |
| `ex:sourceStream` | property, string | The OpenRig telemetry stream, `events` or `transitions`. The `transitions` stream is the `queue-transitions` stream in the OpenRig telemetry page envelope. |
| `ex:sourceIdentityStatus` | property, string | States that telemetry metadata is source metadata and the actor is not authenticated. |
| `ex:originalSourceTimestamp` | property, plain string | The timestamp exactly as reported by OpenRig. For queue transitions this is `ts`. For telemetry this is `originalTimestamp`. A value without a timezone was interpreted by OpenRig as UTC. |
| `ex:normalizedSourceTimestamp` | property, plain string | Telemetry only. The `createdAt` value that OpenRig telemetry normalized to UTC milliseconds, exactly as stored. |
| `ex:originalRecordedAt` | property, plain string | The creation time of the source receipt in Antares Core, exactly as returned by Antares Core. |
| `ex:sourceTimePrecision` | property, plain string | The unit indicated by the number of fractional digits in the original source timestamp: second, millisecond, microsecond, nanosecond, or other. This describes the representation and does not establish clock accuracy. |
| `ex:sourceTimeTruncated` | property, boolean | True when projecting the source timestamp into typed TOP date-time values discarded nonzero fractional digits. Otherwise false. |
| `ex:sourceTimezoneAssumed` | property, boolean | Telemetry only. True when the original source timestamp had no timezone and UTC was assumed. |

If a source timestamp is absent, the corresponding original-value field is omitted.

## TOP terms as used here

| Term | Meaning in this example |
|---|---|
| `top:observedAt` | The time reported for the source event: the queue transition `ts`, or telemetry `createdAt` (OpenRig's millisecond UTC normalization). It is not the time the adapter read the record. On the two recorder agents it is the Antares Core creation time of the first selected row, which can change if that first row differs between runs. |
| `top:validFrom` | Same source event time as `top:observedAt`, on versioned nodes. |
| `top:recordedAt` | The time Antares Core created the source receipt (its system `createdAt`), not the time the TOP projection was created. |
| `top:startTime` | On a journal activity, the timestamp of that single transition. The transition is treated as an instantaneous activity. |
| `top:precededBy` | Links a journal activity to the previous exported transition for the same queue item. If retained history is incomplete, that transition may not be the immediately preceding one. |
| `prov:wasGeneratedBy` | Links a journal outcome to the activity that produced it. Replaces the undefined `top:producedBy`. |
| `top:integrityHash`, `top:verifiesOutcome` | A receipt digest and its link to the outcome. A matching digest is not a signature, does not authenticate the actor and does not prove the work succeeded. |

Antares Core stores scalar property values as strings. On readback, `top_store.py` restores `xsd:dateTime` for the TOP date-time predicates, `xsd:string` for `top:status`, and `xsd:boolean` for `ex:sourceTimeTruncated` and `ex:sourceTimezoneAssumed`. Other scalar values, including the original timestamp strings, are read back as plain strings.

## Timestamps

OpenRig records queue transitions with millisecond precision. OpenRig telemetry converts source timestamps to UTC with millisecond precision and retains the original value in originalTimestamp. A telemetry timestamp without a timezone is treated as UTC.

Typed TOP timestamps (top:observedAt, top:validFrom, top:startTime, and top:recordedAt) are written with microsecond precision. Digits beyond six fractional digits are discarded. The output uses +00:00 for UTC and may add or remove trailing fractional zeros, so its formatting does not indicate the precision of the source.

top:observedAt and top:validFrom represent the time reported for the source event. top:recordedAt is the time Antares Core created the source receipt. Each projected record preserves the original source and recording timestamps as strings in ex:originalSourceTimestamp and ex:originalRecordedAt, together with precision and truncation fields. Use those original values when exact timestamps are required. Ordering uses the original source timestamps with nanosecond precision.

## NGSI-LD layers

The source receipt entities written by `mirror.py` and `telemetry_export.py` (`JournalEvent`, `OpenRigTelemetryV2`, `OpenRigCoverage`) are sent without an `@context` or `Link` header. Their unprefixed attributes, such as `sourceEvent`, `sourceQueueId`, `eventState`, `sourceMetadata`, `eventKind` and `streamName`, therefore fall into the NGSI-LD default context, `https://uri.etsi.org/ngsi-ld/default-context/`. For example, `sourceQueueId` on a source receipt and `ex:sourceQueueId` in the TOP projection are different IRIs for related data.

The projected TOP entities written by `top_store.py` use full IRIs as attribute names, so they keep the `https://top.scientix.ai/v1#`, `http://www.w3.org/ns/prov#` and `https://example.org/openrig-pilot#` namespaces. This example documents the two layers rather than adding an `@context` to the source receipts, so the vendored writers stay close to their source.
