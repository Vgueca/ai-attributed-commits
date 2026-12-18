# Repository selection

[repositories.csv](repositories.csv) has one row per GitHub repository in the
initial search. We searched for Java repositories with at least 100 stars and
excluded forks. For the 279 projects in the final corpus, filter on
`in_corpus = True`. The companion dataset's `repositories.csv` describes only
those 279 projects.

## Follow the selection

1. **Collection.** Of 26,703 projects, 10,509 had no recorded push since January 2022 and six were on a safety blocklist. We scanned the 16,188 rows with `collection = detected`. The `snapshot` column identifies the Git revision.
2. **Attribution.** `hca_commits` counts high-confidence attributions from commit metadata or qualifying pull requests. `ca_commits` counts candidates for review. These are counts at selection time.
3. **Exclusions.** We excluded two projects with more than 50,000 Java commits in the processing window and two near-duplicates. When two histories shared at least 90% of each project's Java commits, we kept the project with more stars. `duplicate_of` identifies the retained project.
4. **Threshold.** In `selection`, 268 projects are `selected` because they reached 50 high-confidence attributions. Of 15 more that could reach 50 through candidate review, 11 qualified (`selected_after_ca_validation`).

The [threshold counts](../figures/threshold_ladder.csv) use the projects remaining
after step 3. At 50, the 268 projects account for 65,540 of 78,800 high-confidence
attributions. The final corpus also includes the 11 additional projects and
applies further checks to individual commits.

[commits_not_in_corpus.csv](commits_not_in_corpus.csv) lists 43 commits omitted
during processing. We lacked GitHub records for 32 and developer identity records
for 11. These commits have no row in the companion dataset.
