# Verification

Written by `make verify` (`scripts/verify.sh` + `pipeline/verify.py`). No timestamps, so the report is itself reproducible.

**Result: ALL CHECKS PASS**

| check | result |
|---|---|
| Rebuild #1 from an empty database (volume deleted) completes | pass |
| Rebuild #2 on top of #1 completes | pass |
| All dbt tests pass in both rebuilds (217/217 and 217/217) | pass |
| Every table identical between rebuilds (70 tables: row count and checksum) | pass |
| Every generated file byte-identical between rebuilds (17 files: README, docs, charts) | pass |
| Profiler (pandas) and dbt audit (SQL) agree on every data-problem count | pass |
| Generated README and docs equal the committed versions (every number in them reproduces from raw/) | pass |

dbt: 46 models built, 217 tests.

## Table fingerprints (rebuild #2)

Row count and MD5 of the table's rows rendered as text and sorted (`pipeline/fingerprint.py`).

| table | rows | checksum |
|---|---|---|
| `audit.audit_data_problems` | 46 | `54cb54f2cde2b4beaea511669b3c6ab1` |
| `audit.audit_name_company_evidence` | 3 | `4aa13a936453ee4adb2b674e4a017718` |
| `audit.audit_raw_load` | 106 | `3687530ed5a9658cdbc2e568d9acaf11` |
| `intermediate.int_months` | 7 | `531a1c7ef84e8d7a10e45642f83e8667` |
| `intermediate.int_people__clusters` | 4,966 | `492eca2135147e4c1f22298b9720b2d8` |
| `intermediate.int_people__identifiers` | 7,459 | `4cd8a837c66d2e3c7391cd626e3c9633` |
| `intermediate.int_people__name_company_candidates` | 454 | `5d23ad15cb4ad2c431a261c2ca3d22a0` |
| `intermediate.int_people__name_company_links` | 235 | `c88d892ec216490cf08381578b83a758` |
| `intermediate.int_people__records` | 4,966 | `f320cabd3a985e6c32ccc4f0ac839157` |
| `intermediate.int_people__strong_clusters` | 4,966 | `82521d5f7ef144f68833e57000e5ef4b` |
| `intermediate.int_run_credits` | 9,546 | `c066610290e192e6e57d68e4190179ec` |
| `intermediate.int_run_free_repeats` | 9,546 | `86392e3e8bd2d13ef9c3b2a227244090` |
| `intermediate.int_subscription_periods` | 52 | `3992f9f5ec2cfd371ddecc6d7888ea63` |
| `intermediate.int_workspaces` | 73 | `5070d6bb62aec4505339bb0e7faae1cd` |
| `marts.agg_ad_spend_monthly` | 18 | `f047f9217987ba6f7e7bca17f1410fc9` |
| `marts.agg_marketing_channels` | 14 | `e29444d792bb13c76460d83d2820d40f` |
| `marts.agg_mrr_movements` | 7 | `228ae75ba7f532263a8373aba794bf92` |
| `marts.agg_people_sources` | 18 | `8ba5bf3087421827af2abe4821ad4644` |
| `marts.agg_quota_by_workspace` | 758 | `a5c706bc8ef8724c1c200cbd8b0a1337` |
| `marts.agg_quota_daily` | 546 | `fe1f16de1085e93ab0f6aa28ea65b465` |
| `marts.agg_quota_forecast` | 6 | `4f77130d50d8d7e7789d0c120b9c6b85` |
| `marts.dim_people` | 2,907 | `7e2cf10723c3ed2e2d7cb3e2b7163456` |
| `marts.dim_workspaces` | 73 | `59be2b903e4c497c5587c0417387c9e1` |
| `marts.fct_enrich_runs` | 9,546 | `ea552bf19fb7ec429dfaa826a51f7a2d` |
| `marts.fct_mrr_monthly` | 265 | `35c083fb999661a8335d90b4aef9da91` |
| `marts.fct_provider_calls` | 271,010 | `4c563398b0fca77a0142ebe52059570c` |
| `marts.fct_revenue_leaks` | 69 | `cd76c1eada343cc2064bb1bb99cfd8c3` |
| `marts.fct_workspace_monthly` | 265 | `1afb55c5f048b0d9e6929ee9a2c9d383` |
| `marts.person_source_map` | 4,966 | `5ca3bb3fc360a1e52735c0e40d174ae2` |
| `raw._load_manifest` | 106 | `6808bad3005caa66492a18be2b63a6dd` |
| `raw.ad_spend` | 732 | `aba14350605c81abcda142ce37bf6e99` |
| `raw.credit_ledger` | 19,297 | `a4290641272f8845723f91aebc6b7731` |
| `raw.crm_contacts` | 1,259 | `37386fd15bf814f7145ff5f085ae31ee` |
| `raw.enrich_runs` | 9,546 | `7e50a22e479c00c4d0a3802014aa9e82` |
| `raw.invoices` | 137 | `e2b10dad0f12cdabfa87f54b0a87683e` |
| `raw.plans` | 4 | `c688209415d5a9e945af1210a6f204db` |
| `raw.product_events` | 32,226 | `84fc044d943c1855480c16c88080809e` |
| `raw.provider_calls` | 273,169 | `abd9042eb76aec93ff1102ffdfe902ec` |
| `raw.provider_quotas` | 24 | `b5d84af70e5f0a6dd9e6a192ef08324c` |
| `raw.scraped_profiles` | 1,542 | `2baf90cfd5fb851b72d692cc5aa6e202` |
| `raw.signup_attribution` | 73 | `4cb6c73fcc64700159d76d9be649cc6b` |
| `raw.subscriptions` | 52 | `6eaa6447843c70e1bdf0c6abd69a39f0` |
| `raw.users` | 226 | `a3ef51e05642ce692f495a4721a78e1e` |
| `raw.vendor_people` | 2,165 | `77acb6cc9e7e6c21e8b8475e1db68ed7` |
| `raw.workspace_plan_history` | 83 | `f173b281ca5761c18775ccc66affea1f` |
| `raw.workspaces` | 73 | `5d18b0a20c49da2af426f43cfc70db1c` |
| `seeds.city_aliases` | 9 | `9e5fd6e43b48f75abdca4c1652c30abd` |
| `seeds.currency_rates` | 2 | `e9ed423a5a8a0b6ae47054fa826d5786` |
| `seeds.internal_workspaces` | 3 | `d6813c5734ba6de144d447ac78d5db5c` |
| `seeds.referrer_channels` | 2 | `8df9f8a6f446c877df3db26e45078a83` |
| `seeds.title_aliases` | 17 | `7b09821e9d65479bebc222ce636b9776` |
| `seeds.utm_campaigns` | 6 | `dcddeb4bf7f7edbc037c17cba98905e1` |
| `seeds.utm_sources` | 9 | `ece1781ac8998459724c2eaf717226a4` |
| `staging.stg_ad_spend` | 732 | `3f112940f8917442e4b3f945b8e84bd6` |
| `staging.stg_credit_ledger` | 19,297 | `2255ef99d8a14fb401d9e4e6196eeabe` |
| `staging.stg_crm_contacts` | 1,259 | `9d827f1b6f74b9dd9017c966bf1a1505` |
| `staging.stg_enrich_runs` | 9,546 | `a58b5497602889b330f3711ae65227b1` |
| `staging.stg_invoices` | 137 | `d8dd055e7256ce615bfa01a1e8f7d3b3` |
| `staging.stg_plans` | 4 | `90161c0e9554bd7b9ae1f4fdd2a9470c` |
| `staging.stg_product_events` | 32,226 | `6b74fa771ccbcdd392c9da1b7ee0a69c` |
| `staging.stg_provider_calls` | 271,010 | `dfeefc2a64a50a6d08aed88a04852b33` |
| `staging.stg_provider_quotas` | 24 | `118ff157a36a1ac21aa5a0e9064af50f` |
| `staging.stg_scraped_profiles` | 1,542 | `611405af9d43cb419a42653b5c60888a` |
| `staging.stg_signup_attribution` | 73 | `e3cff4bf8f93c1f8671d7957ea2f746c` |
| `staging.stg_subscriptions` | 52 | `09fc86396380e1fb841a6c9df8426131` |
| `staging.stg_users` | 226 | `866e8c64ad9acef4272f1792b164e0e6` |
| `staging.stg_vendor_people` | 2,165 | `ad45047bdd3161e90274661d19c3df4d` |
| `staging.stg_vendor_people_emails` | 2,636 | `5bcaa9143c7216c4edf9111db6539db7` |
| `staging.stg_workspace_plan_history` | 83 | `f5bf72d961732820cf85a13b193655c2` |
| `staging.stg_workspaces` | 73 | `0043d8b9ac89401401a61875782d0ce4` |

## Generated files (SHA-256, rebuild #2)

| file | sha256 |
|---|---|
| `README.md` | `b29215a9885c6dba...` |
| `docs/ANSWERS.md` | `e668d429e2b21396...` |
| `docs/PEOPLE_MERGE.md` | `f74d6c3c94637b8d...` |
| `docs/charts/q1_queue_by_hour.png` | `3d9b882c49801d2d...` |
| `docs/charts/q1_wait_distribution.png` | `6326e3b0204453df...` |
| `docs/charts/q2_forecast.png` | `0ac14bafabe9911d...` |
| `docs/charts/q2_quota_eaters.png` | `520de4e73a500fa8...` |
| `docs/charts/q3_margin_by_plan_field.png` | `25205a7adc0a9a6e...` |
| `docs/charts/q3_top_cost.png` | `97c3cc21f3e9be52...` |
| `docs/charts/q4_mrr.png` | `64f693b94942347b...` |
| `docs/charts/q4_weekly_runs.png` | `2fa0d0af5c0f60b2...` |
| `docs/charts/q5_fill.png` | `24a94f2646a8f593...` |
| `docs/charts/q5_overlap.png` | `0366a0cb679a9844...` |
| `docs/charts/q6_cac.png` | `06eb8a2c75de5252...` |
| `docs/charts/q6_channels.png` | `0f298a98e6e54f3f...` |
| `docs/charts/q7_leaks.png` | `a71eaa7c75b8948b...` |
| `docs/charts/q7_mrr_movements.png` | `1e2166274bc5c58a...` |
