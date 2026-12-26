
## REA pin caveat (16:10, from ViewPoint_REA)
bb02af691e also contains 3 units still under review: RV_CONTACT_MASK_DISTANCE_BRC, RV_EYE_RAY_PIXEL_DISAGREEMENT_BRB, RV_FORWARD_RAY_INTERVAL_BRC. Do not gate check.sh on them. For the u5 contact pair use RV_DECLARED_CONTACT_DISPLACEMENT (accepted). Findings on the three are welcome: set "unit" to their id and note "unaccepted at pin".
