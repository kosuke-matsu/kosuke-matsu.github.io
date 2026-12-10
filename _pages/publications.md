---
layout: page
permalink: /publications/
title: Publications
description:
nav: true
nav_order: 1
venue_legend:
  - venue: HPCA
    label: International conference
  - venue: NeurIPS WS
    label: Workshop
  - venue: SWoPP
    label: Domestic conference
  - venue: arXiv
    label: Preprint
---

<!-- _pages/publications.md -->

<!-- Bibsearch Feature -->

{% include bib_search.liquid %}

<ul class="publication-legend" aria-label="Publication label legend" role="list">
  {% for item in page.venue_legend %}
    {% assign venue = site.data.venues[item.venue] %}
    <li>
      <span class="publication-legend-swatch" style="background-color: {{ venue.color }}" aria-hidden="true"></span>
      {{ item.label }}
    </li>
  {% endfor %}
</ul>

<div class="publications">

{% bibliography %}

</div>
