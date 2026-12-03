# Guide

This guide introduces Pigeon, shows how to run it, and explains how to make an open-weight model available through it.

- [Concepts](concepts.md): what Pigeon is, the model-spec idea, and the three model kinds
- [Running Pigeon](running.md): the quickstart, environment variables, and a first request
- [Docker](docker.md): the containerized setup
- [Providers](providers.md): the swappable inference backends (`mock`, `live`, `local`)
- [Hosting a Model](hosting.md): make an open-weight model callable through Pigeon, end to end
- [Inference](inference.md): how a classify request becomes a normalized score
- [Model Specs](model-specs.md): the YAML recipe that describes a model
- [Policies](policies.md): what policies to give a model, and the RMC policy packs
- [Authentication & Organizations](authentication.md): bearer tokens, orgs, and the master token

If you are integrating Pigeon into a product, see [Integrations](../integrations/) for how [Coop](../integrations/coop.md) and [Osprey](../integrations/osprey.md) consume it. For the HTTP contract, see the [API Reference](../api/).
