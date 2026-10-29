# HealthFC development error analysis

Incorrect predictions: 9/30.

These examples are now being inspected for development. Any subsequent improvement must be evaluated on different examples.

The cause of each mistake has not yet been established.

## Error types by reference and prediction

| Reference | Prediction | Count |
|---|---|---:|
| not_enough_information | refuted | 2 |
| refuted | not_enough_information | 3 |
| refuted | supported | 3 |
| supported | not_enough_information | 1 |

## Error 1 — dataset row 365

**Claim:** Does taking rosehip powder for rheumatoid arthritis improve symptoms?

**Reference:** refuted

**Prediction:** not_enough_information

**Supplied evidence:**

In rheumatoid arthritis, the only available study finds a computational advantage for rose hip powder.

**Review notes:** Not assessed yet.

## Error 2 — dataset row 567

**Claim:** Are there effective alternatives to the breathing mask (CPAP) for sleep apnea?

**Reference:** refuted

**Prediction:** supported

**Supplied evidence:**

The authors of an overview of 2013 see such interventions as a possible alternative for those patients who reject the breathing mask: During the day of fatigue they lead to a similar improvement as standard therapy, but they are not so good at reducing breath loss [2]. However, since the breath loss has a decisive influence on subsequent diseases, standard therapy is preferable if possible. Overall, oxygen therapy is significantly less helpful than CPAP [3]. Conclusion For patients who reject standard therapy with breathing mask, there are numerous other treatment options available – but these are not as effective in the decisive symptoms as CPAP.

**Review notes:** Not assessed yet.

## Error 3 — dataset row 350

**Claim:** Does an extract from the African black bean (active ingredient 5-hydroxytryptophan) help against lovesickness?

**Reference:** not_enough_information

**Prediction:** refuted

**Supplied evidence:**

There is no scientific evidence that the preparation can actually relieve mental pain after separation from a beloved partner.

**Review notes:** Not assessed yet.

## Error 4 — dataset row 26

**Claim:** Does microimmunotherapy improve symptoms of allergies, cancer, joint inflammation, autoimmune diseases, dementia or various viral infections?

**Reference:** not_enough_information

**Prediction:** refuted

**Supplied evidence:**

None of these studies are meaningful – because they are poorly carried out and the published data are incomplete. They cannot give any indication of the benefits of microimmune therapy. Entitled doubts Since microimmune therapy preparations are highly diluted as homeopathic agents, we have fundamental doubts about the method.

**Review notes:** Not assessed yet.

## Error 5 — dataset row 573

**Claim:** Does the active ingredient rivaroxaban (drug Xarelto) have a higher risk of dangerous bleeding than other anticoagulants?

**Reference:** refuted

**Prediction:** not_enough_information

**Supplied evidence:**

A summary analysis of studies published so far on rivaroxaban in particular also finds overall less fatal bleeding than in the use of vitamin K antagonists (cumarine) [4], although there has been no overall difference in the number of premature deaths. The comparison of rivaroxaban with other factor Xa inhibitors shows only very small differences: According to a recent summary of several meta-analyses, the active substance of Xarelto does not perform best, but the result is uncertain. Overall, these drugs have the same effect as the older vitamin K antagonist treatment, but with a significantly lower risk of bleeding – the risk is almost halved. According to this, the new drugs avoid strokes more effectively than the older ones, with regard to the risk of bleeding there is no difference.

**Review notes:** Not assessed yet.

## Error 6 — dataset row 531

**Claim:** Does coffee affect cancer death risk?

**Reference:** refuted

**Prediction:** supported

**Supplied evidence:**

Both studies concluded that coffee consumption has no effect on cancer mortality. In other words, coffee generally does not seem to favor or prevent death through cancer. For breast cancer, prostate cancer, pancreatic cancer and bladder cancer there seems to be no association with the consumption of coffee. Conclusion: Coffee consumption does not seem to affect cancer mortality. They did not detect any influence of coffee on the number of cancer deaths.

**Review notes:** Not assessed yet.

## Error 7 — dataset row 709

**Claim:** Does hypnosis help with chronic bowel problems?

**Reference:** supported

**Prediction:** not_enough_information

**Supplied evidence:**

At first glance, numerous studies indicate that hypnosis therapy is helpful in the case of intestinal problems, even systematic overviews come to this conclusion [1] [2] [3]. A new study from Vienna [3] also demonstrates an improvement in the quality of life by hypnosis therapy after one year, but many patients no longer completed the questionnaire at the end of the study, i.e. In hypnosis (in hypnotic trance), attention is focused primarily on a particular point in which much of the other perceptions and thoughts are hidden. A slight hypnotic trance can also be experienced in everyday life, such as jogging. In hypnosis the patient is not willless, his protective mechanisms also work in trance [5].

**Review notes:** Not assessed yet.

## Error 8 — dataset row 424

**Claim:** Does regular consumption of coffee increase the risk of heart disease such as heart attack or stroke?

**Reference:** refuted

**Prediction:** supported

**Supplied evidence:**

Their results show: even those who drink coffee regularly should not have an increased risk of being hit by heart attack, stroke and co [1]. It is therefore conceivable that coffee does not increase the probability of dying early due to heart problems or other reasons. Not only does coffee probably not harm the heart: the studies published so far even provide evidence that it could be healthy for the heart in moderate amounts (three to four cups a day) and may reduce the risk of cardiovascular disease. Their results suggest that moderate amounts of coffee (three to four cups) also reduce the risk of premature death from cardiovascular disease or other causes [2.3]. Neither the two systematic survey work [5.6] nor the cohort study found a statistical link between coffee consumption and the occurrence of atrial fibrillation when other factors such as smoking, alcohol consumption or advanced age were taken into account in the evaluation.

**Review notes:** Not assessed yet.

## Error 9 — dataset row 481

**Claim:** Is wheat lectin, which is found in high amounts especially in whole wheat, harmful to health?

**Reference:** refuted

**Prediction:** not_enough_information

**Supplied evidence:**

Although there is so far no evidence of the danger of wheat lecithin, which has been part of our diet for millennia, it is claimed via the Internet and the media that it could not only cause intestinal damage in humans. However, for a causal relationship to these diseases there are no tangible indications [5]. Questions to the whole grain All in all, the information from the scientific literature is therefore rather unsatisfactory: the present studies in animals (in vivo) and cells in the test tube (in vitro) [4] do not provide a basis for alarming. Our conclusion Based on the current study situation, a waiver of wheat whole grain products does not seem to make sense. At present, a risk from wheat lecithin is simply not tangible – quite in contrast to the advantages of a balanced diet that contains a lot of whole grain.

**Review notes:** Not assessed yet.
