# Welcome

Welcome to the Pigeon documentation! Visit [Pigeon on GitHub](https://github.com/roostorg/pigeon#readme) for source code and project information.

Pigeon makes open-weight safety models usable inside [Coop](https://github.com/roostorg/coop) and [Osprey](https://github.com/roostorg/osprey) with the same effort as adding a hosted API. A model is described by a **model spec** (a small YAML recipe), not a per-model integration package. Pigeon is a service: consumers call it over HTTP, and it holds the model specs, the provider credentials, and the response-parsing logic. It also runs standalone, as a way to manage and send requests to open weights across any inference provider, without Coop or Osprey.

> **Pigeon is a prototype.** It is not production-ready, and should not be considered usable or stable in any way. Prototyping happens under the [`prototype` branch](https://github.com/roostorg/pigeon/tree/prototype).

These docs are split into a few guides, depending on what you're looking for:

- [Guide](guide/): what Pigeon is, how to run it, and how to write model specs
- [API Reference](api/): technical reference for Pigeon's HTTP API
- [Integrations](integrations/): how Coop and Osprey consume Pigeon

Note that the docs are versioned; other versions can be found at the [documentation site index](https://roostorg.github.io/pigeon/).

## Install Pigeon

Pigeon runs from source today. The [Running Pigeon](guide/running.md) guide covers the quickstart, and [Docker](guide/docker.md) covers the containerized setup.

## Contributing

Pigeon is an open source project from [ROOST](https://roost.tools) and the community. We welcome contributions and benefit from diverse perspectives and expertise in building safer online spaces.

If you're new to the project, we recommend you:

- Read the [Code of Conduct](https://github.com/roostorg/.github/blob/main/CODE_OF_CONDUCT.md) to understand our community standards
- Review the [Contributing Guidelines](https://github.com/roostorg/.github/blob/main/CONTRIBUTING.md) for all ROOST projects
- Join us in [#pigeon](https://discord.gg/JkSpezAnp6) in the ROOST Discord server to discuss and help plan what shape Pigeon will take

Writing code is not the only way to help the project. Reviewing pull requests, answering questions, providing feedback, and improving the documentation are all priceless contributions.

### Report an issue

Found a bug or have a feature request? We'd love to hear from you!

- Search [existing issues](https://github.com/roostorg/pigeon/issues) to see if it's already been filed
- Create a [new issue](https://github.com/roostorg/pigeon/issues/new) if it's unique

## Get help

If you need help with Pigeon or want to get in touch, you are always welcome to:

- [Open a discussion](https://github.com/roostorg/pigeon/discussions) with the community
- [Join our Discord server](https://discord.gg/97GQqtNAkE) to chat with contributors, adopters, and other community members
