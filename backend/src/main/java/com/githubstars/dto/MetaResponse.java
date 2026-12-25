package com.githubstars.dto;

import java.util.List;

public record MetaResponse(List<FacetItem> categories, List<FacetItem> languages, List<FacetItem> topics,
                           List<FacetItem> platforms, List<FacetItem> pools, List<FacetItem> tracks,
                           List<FacetItem> difficulties, List<FacetItem> deployModes, List<FacetItem> skillKinds,
                           Integer catalogVersion, java.time.LocalDate snapshotDate) {
}
