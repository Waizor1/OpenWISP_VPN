Docker OpenWISP with Passwall2 Plugin
=====================================

.. seealso::

    **Source code**: `github.com/openwisp/docker-openwisp
    <https://github.com/openwisp/docker-openwisp>`_.

This repository is effectively based on Docker OpenWISP ``25.10.2`` and
adds local Passwall2/OpenWrt management extensions in a separate
``openwisp_vpn_plugin`` customization layer.

Docker OpenWISP still provides the isolated and reproducible environment
used to run the stack, while the plugin provides the current Passwall2
management baseline documented in the developer guides.

The following diagram illustrates the role of Docker OpenWISP within the
OpenWISP architecture.

.. figure:: images/architecture-v2-docker-openwisp.png
    :target: ../_images/architecture-v2-docker-openwisp.png
    :align: center
    :alt: OpenWISP Architecture: Docker OpenWISP

    **OpenWISP Architecture: highlighted Docker OpenWISP**

.. important::

    For an enhanced viewing experience, open the image above in a new
    browser tab.

    Refer to :doc:`/user/architecture` for more information.

.. toctree::
    :caption: Docker OpenWISP Usage Docs
    :maxdepth: 1

    ./user/quickstart.rst
    ./user/architecture.rst
    ./user/settings.rst
    ./user/customization.rst
    ./user/faq.rst

.. toctree::
    :caption: Docker OpenWISP Developer Docs
    :maxdepth: 2

    ./developer/instructions.rst
    ./developer/passwall2-support-matrix-and-invariants.rst
    ./developer/passwall2-openwisp-architecture.rst
    ./developer/passwall2-openwisp-implementation-plan.rst
    ./developer/passwall2-workspace/index.rst
