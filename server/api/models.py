"""自动生成，勿手改：python tools/gen_django_models.py"""
from django.contrib.postgres.fields import ArrayField
from django.db import models


class DictTenant(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.TextField()
    type = models.TextField()
    contact = models.TextField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_tenant'
        managed = False


class DictBrand(models.Model):
    id = models.BigAutoField(primary_key=True)
    tenant_id = models.ForeignKey('DictTenant', db_column='tenant_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    name_t = models.TextField()
    name_s = models.TextField()
    ownership = models.TextField()
    owner_note = models.TextField(null=True, blank=True)
    can_offline_by = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_brand'
        managed = False


class DictCollection(models.Model):
    id = models.BigAutoField(primary_key=True)
    tenant_id = models.ForeignKey('DictTenant', db_column='tenant_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    name_t = models.TextField()
    name_s = models.TextField()
    slug = models.TextField()
    domain = models.TextField(null=True, blank=True)
    theme = models.JSONField()
    operator_note = models.TextField(null=True, blank=True)
    can_offline_by = models.TextField(null=True, blank=True)
    is_public = models.BooleanField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_collection'
        managed = False


class DictCollectionDictionary(models.Model):
    id = models.BigAutoField(primary_key=True)
    collection_id = models.ForeignKey('DictCollection', db_column='collection_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    dictionary_id = models.BigIntegerField()
    sort_order = models.IntegerField()
    is_listed = models.BooleanField()
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_collection_dictionary'
        managed = False


class DictUser(models.Model):
    id = models.BigAutoField(primary_key=True)
    username = models.TextField()
    email = models.TextField(null=True, blank=True)
    display_name = models.TextField()
    password_hash = models.TextField()
    bio = models.TextField(null=True, blank=True)
    is_superadmin = models.BooleanField()
    is_active = models.BooleanField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_user'
        managed = False


class DictDictionary(models.Model):
    id = models.BigAutoField(primary_key=True)
    tenant_id = models.ForeignKey('DictTenant', db_column='tenant_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    brand_id = models.ForeignKey('DictBrand', db_column='brand_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    name_t = models.TextField()
    name_s = models.TextField()
    slug = models.TextField()
    intro_t = models.TextField()
    intro_s = models.TextField()
    description_t = models.TextField()
    description_s = models.TextField()
    license_code = models.TextField()
    is_public = models.BooleanField()
    allow_submission = models.BooleanField()
    status = models.TextField()
    quota_soft_limit = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_dictionary'
        managed = False


class DictDictionaryMember(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    user_id = models.ForeignKey('DictUser', db_column='user_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    role = models.TextField()
    granted_by = models.ForeignKey('DictUser', db_column='granted_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_dictionary_member'
        managed = False


class DictPage(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    page_type = models.TextField()
    title_t = models.TextField()
    title_s = models.TextField()
    content_t = models.TextField()
    content_s = models.TextField()
    content_t_status = models.TextField()
    content_s_status = models.TextField()
    version_no = models.IntegerField()
    is_current = models.BooleanField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_page'
        managed = False


class DictQuotaSnapshot(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    snapshot_date = models.DateField()
    entry_count = models.IntegerField()
    storage_bytes = models.BigIntegerField()
    member_count = models.IntegerField()
    monthly_active_editors = models.IntegerField()
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_quota_snapshot'
        managed = False


class DictPhonology(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    region_id = models.BigIntegerField(null=True, blank=True)
    type = models.TextField()
    code = models.TextField()
    name_t = models.TextField()
    name_s = models.TextField()
    ipa = models.TextField(null=True, blank=True)
    roman = models.TextField(null=True, blank=True)
    tone_value = models.TextField(null=True, blank=True)
    sort_order = models.IntegerField()
    is_absent = models.BooleanField()
    is_active = models.BooleanField()
    merged_into_id = models.ForeignKey('DictPhonology', db_column='merged_into_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_phonology'
        managed = False


class DictMcGroup(models.Model):
    code = models.TextField(null=True, blank=True)
    type = models.TextField()
    name_t = models.TextField()
    name_s = models.TextField()
    sort_order = models.IntegerField()
    note = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'dict_mc_group'
        managed = False


class DictMcPhonology(models.Model):
    id = models.BigAutoField(primary_key=True)
    type = models.TextField()
    code = models.TextField()
    name_t = models.TextField()
    name_s = models.TextField()
    parent_code = models.TextField(null=True, blank=True)
    sort_order = models.IntegerField()
    is_active = models.BooleanField()
    note = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'dict_mc_phonology'
        managed = False


class DictRhymeBook(models.Model):
    id = models.BigAutoField(primary_key=True)
    code = models.TextField()
    name_t = models.TextField()
    name_s = models.TextField()
    era = models.TextField(null=True, blank=True)
    sort_order = models.IntegerField()
    is_active = models.BooleanField()
    note = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'dict_rhyme_book'
        managed = False


class DictRegion(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    region_name_t = models.TextField()
    region_name_s = models.TextField()
    parent_id = models.ForeignKey('DictRegion', db_column='parent_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    region_kind = models.TextField()
    depth = models.IntegerField()
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_region'
        managed = False


class DictPicture(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    picture_url = models.TextField()
    picture_describe_t = models.TextField()
    picture_describe_s = models.TextField()
    created_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_picture'
        managed = False


class DictSpeaker(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    code = models.TextField()
    name_t = models.TextField()
    name_s = models.TextField()
    birth_year = models.IntegerField(null=True, blank=True)
    gender = models.TextField(null=True, blank=True)
    birth_region_id = models.ForeignKey('DictRegion', db_column='birth_region_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    grow_up_region_id = models.ForeignKey('DictRegion', db_column='grow_up_region_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    home_region_id = models.ForeignKey('DictRegion', db_column='home_region_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    region_detail = models.TextField()
    years_in_town = models.IntegerField(null=True, blank=True)
    occupation = models.TextField(null=True, blank=True)
    education = models.TextField(null=True, blank=True)
    migration_note = models.TextField()
    dialect_note = models.TextField()
    consent_status = models.TextField()
    consent_note = models.TextField(null=True, blank=True)
    is_active = models.BooleanField()
    user_id = models.ForeignKey('DictUser', db_column='user_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    claim_status = models.TextField()
    claimed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_speaker'
        managed = False


class DictReferenceAudio(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    region_id = models.ForeignKey('DictRegion', db_column='region_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    speaker_id = models.ForeignKey('DictSpeaker', db_column='speaker_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    storage_key = models.TextField()
    mime_type = models.TextField()
    duration_ms = models.IntegerField()
    sample_rate = models.IntegerField(null=True, blank=True)
    bitrate_kbps = models.IntegerField(null=True, blank=True)
    file_size = models.BigIntegerField(null=True, blank=True)
    recorded_at = models.DateField(null=True, blank=True)
    recorded_by = models.ForeignKey('DictUser', db_column='recorded_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    device = models.TextField(null=True, blank=True)
    license_status = models.TextField()
    consent_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_reference_audio'
        managed = False


class DictBaseCharacter(models.Model):
    id = models.BigAutoField(primary_key=True)
    char_t = models.TextField()
    char_s = models.TextField()
    unicode_codepoint = models.TextField(null=True, blank=True)
    list_section = models.TextField(null=True, blank=True)
    list_order = models.IntegerField(null=True, blank=True)
    mc_status = models.TextField()
    rhyme_book_id = models.ForeignKey('DictRhymeBook', db_column='rhyme_book_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    rhyme_scheme = models.TextField(null=True, blank=True)
    mc_initial_id = models.ForeignKey('DictMcPhonology', db_column='mc_initial_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    mc_final_id = models.ForeignKey('DictMcPhonology', db_column='mc_final_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    mc_tone_id = models.ForeignKey('DictMcPhonology', db_column='mc_tone_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    she = models.TextField(null=True, blank=True)
    kaihe = models.TextField(null=True, blank=True)
    deng = models.SmallIntegerField(null=True, blank=True)
    chongniu = models.TextField(null=True, blank=True)
    from_char_t = models.TextField(null=True, blank=True)
    from_base_id = models.ForeignKey('DictBaseCharacter', db_column='from_base_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    searched_scope = models.TextField(null=True, blank=True)
    mc_text = models.TextField()
    variant_t = ArrayField(models.TextField())
    variant_s = ArrayField(models.TextField())
    ancient_t = ArrayField(models.TextField())
    ancient_s = ArrayField(models.TextField())
    putonghua_pron = models.TextField(null=True, blank=True)
    putonghua_meaning = models.TextField(null=True, blank=True)
    status = models.TextField()
    proposed_by = models.ForeignKey('DictUser', db_column='proposed_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    reviewed_by = models.ForeignKey('DictUser', db_column='reviewed_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_base_character'
        managed = False


class DictCharacter(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    base_character_id = models.ForeignKey('DictBaseCharacter', db_column='base_character_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    character_type = models.TextField()
    section_name = models.TextField(null=True, blank=True)
    section_order = models.IntegerField(null=True, blank=True)
    homoform_order = models.IntegerField()
    replace_character_t = models.TextField(null=True, blank=True)
    replace_character_s = models.TextField(null=True, blank=True)
    char_key = models.TextField()
    char_key_s = models.TextField()
    char_origin_type = models.TextField()
    borrow_method = models.TextField(null=True, blank=True)
    borrow_note = models.TextField(null=True, blank=True)
    status = models.TextField()
    doubt_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_character'
        managed = False


class DictVariantReading(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    variant_reading_serial = models.IntegerField()
    variant_reading_type = models.TextField()
    example_pron = models.TextField(null=True, blank=True)
    note_t = models.TextField()
    note_s = models.TextField()
    note_t_status = models.TextField()
    note_s_status = models.TextField()
    reference = models.TextField(null=True, blank=True)
    source_type = models.TextField()
    source_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_variant_reading'
        managed = False


class DictPron(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    variant_reading_id = models.ForeignKey('DictVariantReading', db_column='variant_reading_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    region_id = models.ForeignKey('DictRegion', db_column='region_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    pron_serial = models.IntegerField()
    roman_complete = models.TextField()
    roman_no_tone = models.TextField(null=True, blank=True)
    ipa = models.TextField(null=True, blank=True)
    note_t = models.TextField()
    note_s = models.TextField()
    note_t_status = models.TextField()
    note_s_status = models.TextField()
    source_type = models.TextField()
    source_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_pron'
        managed = False


class DictPronAudio(models.Model):
    pron_id = models.ForeignKey('DictPron', db_column='pron_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    audio_id = models.ForeignKey('DictReferenceAudio', db_column='audio_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    is_primary = models.BooleanField()
    sort_order = models.IntegerField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_pron_audio'
        managed = False


class DictPronSyllable(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    pron_id = models.ForeignKey('DictPron', db_column='pron_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    seq = models.IntegerField()
    char_id = models.ForeignKey('DictCharacter', db_column='char_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    surface_t = models.TextField()
    surface_s = models.TextField()
    initial_id = models.ForeignKey('DictPhonology', db_column='initial_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    final_id = models.ForeignKey('DictPhonology', db_column='final_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    tone_id = models.ForeignKey('DictPhonology', db_column='tone_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    sandhi_tone_id = models.ForeignKey('DictPhonology', db_column='sandhi_tone_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    sandhi_value = models.TextField(null=True, blank=True)
    ipa = models.TextField(null=True, blank=True)
    roman = models.TextField(null=True, blank=True)
    roman_no_tone = models.TextField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_pron_syllable'
        managed = False


class DictMeaning(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    variant_reading_id = models.ForeignKey('DictVariantReading', db_column='variant_reading_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    meaning_serial = models.IntegerField()
    meaning_class = models.TextField(null=True, blank=True)
    meaning_main_t = models.TextField()
    meaning_main_s = models.TextField()
    meaning_main_t_status = models.TextField()
    meaning_main_s_status = models.TextField()
    source_type = models.TextField()
    source_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_meaning'
        managed = False


class DictSentence(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    meaning_id = models.ForeignKey('DictMeaning', db_column='meaning_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    sentence_serial = models.IntegerField()
    sentence_type = models.TextField()
    sentence_main_t = models.TextField()
    sentence_main_s = models.TextField()
    sentence_main_t_status = models.TextField()
    sentence_main_s_status = models.TextField()
    explanation_t = models.TextField()
    explanation_s = models.TextField()
    source_type = models.TextField()
    source_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_sentence'
        managed = False


class DictVariantCharacter(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    meaning_id = models.ForeignKey('DictMeaning', db_column='meaning_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    variant_character_serial = models.IntegerField()
    variant_character_t = models.TextField()
    variant_character_s = models.TextField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_variant_character'
        managed = False


class DictAudioImportBatch(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    region_id = models.ForeignKey('DictRegion', db_column='region_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    scope = models.TextField()
    speaker_id = models.ForeignKey('DictSpeaker', db_column='speaker_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    file_count = models.IntegerField()
    matched_count = models.IntegerField()
    ambiguous_count = models.IntegerField()
    unmatched_count = models.IntegerField()
    status = models.TextField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_audio_import_batch'
        managed = False


class DictAudioImportItem(models.Model):
    id = models.BigAutoField(primary_key=True)
    batch_id = models.ForeignKey('DictAudioImportBatch', db_column='batch_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    file_name = models.TextField()
    storage_key = models.TextField()
    duration_ms = models.IntegerField(null=True, blank=True)
    match_status = models.TextField()
    matched_pron_id = models.ForeignKey('DictPron', db_column='matched_pron_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    matched_char_id = models.ForeignKey('DictCharacter', db_column='matched_char_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    candidate_count = models.IntegerField()
    review_status = models.TextField()
    reviewed_by = models.ForeignKey('DictUser', db_column='reviewed_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_audio_id = models.ForeignKey('DictReferenceAudio', db_column='created_audio_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_audio_import_item'
        managed = False


class DictWordComponent(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    seq = models.IntegerField()
    char_id = models.ForeignKey('DictCharacter', db_column='char_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    surface_t = models.TextField()
    surface_s = models.TextField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_word_component'
        managed = False


class DictCharacterAlias(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    surface = models.TextField()
    char_key = models.TextField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_character_alias'
        managed = False


class DictCharacterPicture(models.Model):
    id = models.BigAutoField(primary_key=True)
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    picture_id = models.ForeignKey('DictPicture', db_column='picture_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    sort_order = models.IntegerField()
    is_cover = models.BooleanField()

    class Meta:
        db_table = 'dict_character_picture'
        managed = False


class DictCategory(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    parent_id = models.ForeignKey('DictCategory', db_column='parent_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    name_t = models.TextField()
    name_s = models.TextField()
    sort_order = models.IntegerField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_category'
        managed = False


class DictCharacterCategory(models.Model):
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    category_id = models.ForeignKey('DictCategory', db_column='category_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)

    class Meta:
        db_table = 'dict_character_category'
        managed = False


class DictRevision(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    version_no = models.IntegerField()
    base_version_id = models.ForeignKey('DictRevision', db_column='base_version_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    status = models.TextField()
    summary = models.TextField()
    source_variant = models.TextField()
    snapshot = models.JSONField()
    is_rollback = models.BooleanField()
    reviewed_by = models.ForeignKey('DictUser', db_column='reviewed_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_comment = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_revision'
        managed = False


class DictRevisionField(models.Model):
    id = models.BigAutoField(primary_key=True)
    revision_id = models.ForeignKey('DictRevision', db_column='revision_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    field_path = models.TextField()
    change_type = models.TextField()
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = 'dict_revision_field'
        managed = False


class DictDraft(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    user_id = models.ForeignKey('DictUser', db_column='user_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    payload = models.JSONField()
    client_updated_at = models.DateTimeField(null=True, blank=True)
    server_updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_draft'
        managed = False


class DictEntryLink(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    source_character_id = models.ForeignKey('DictCharacter', db_column='source_character_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    source_field = models.TextField(null=True, blank=True)
    target_text = models.TextField()
    target_character_id = models.ForeignKey('DictCharacter', db_column='target_character_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_entry_link'
        managed = False


class DictDiscussionTopic(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    title = models.TextField()
    body = models.TextField()
    is_pinned = models.BooleanField()
    is_locked = models.BooleanField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_discussion_topic'
        managed = False


class DictDiscussionPost(models.Model):
    id = models.BigAutoField(primary_key=True)
    topic_id = models.ForeignKey('DictDiscussionTopic', db_column='topic_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    body = models.TextField()
    reply_to_id = models.ForeignKey('DictDiscussionPost', db_column='reply_to_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_discussion_post'
        managed = False


class DictNotification(models.Model):
    id = models.BigAutoField(primary_key=True)
    user_id = models.ForeignKey('DictUser', db_column='user_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    actor_id = models.ForeignKey('DictUser', db_column='actor_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    type = models.TextField()
    payload = models.JSONField()
    dedup_key = models.TextField()
    aggregate_count = models.IntegerField()
    is_read = models.BooleanField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_notification'
        managed = False


class DictAuditLog(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    actor_id = models.ForeignKey('DictUser', db_column='actor_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    action = models.TextField()
    target_type = models.TextField(null=True, blank=True)
    target_id = models.BigIntegerField(null=True, blank=True)
    detail = models.JSONField()
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_audit_log'
        managed = False


class DictSensitiveWord(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    word = models.TextField()
    action = models.TextField()
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_sensitive_word'
        managed = False


class DictReport(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    target_type = models.TextField()
    target_id = models.BigIntegerField()
    reason = models.TextField()
    reporter_id = models.ForeignKey('DictUser', db_column='reporter_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    status = models.TextField()
    handled_by = models.ForeignKey('DictUser', db_column='handled_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    handled_at = models.DateTimeField(null=True, blank=True)
    handled_note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_report'
        managed = False


class DictDocument(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    code = models.TextField()
    title = models.TextField()
    author = models.TextField(null=True, blank=True)
    publisher = models.TextField(null=True, blank=True)
    publish_year = models.IntegerField(null=True, blank=True)
    edition = models.TextField(null=True, blank=True)
    volume = models.TextField(null=True, blank=True)
    total_pages = models.IntegerField(null=True, blank=True)
    series = models.TextField(null=True, blank=True)
    holding_url = models.TextField(null=True, blank=True)
    language = models.TextField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    license_type = models.TextField()
    license_holder = models.TextField(null=True, blank=True)
    license_scope = models.TextField()
    license_expire = models.DateField(null=True, blank=True)
    source_url = models.TextField(null=True, blank=True)
    related_document_id = models.ForeignKey('DictDocument', db_column='related_document_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_document'
        managed = False


class DictCitation(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    document_id = models.ForeignKey('DictDocument', db_column='document_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    target_type = models.TextField()
    target_id = models.BigIntegerField()
    page_from = models.IntegerField(null=True, blank=True)
    page_to = models.IntegerField(null=True, blank=True)
    quote_type = models.TextField()
    excerpt = models.TextField(null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    sort_order = models.IntegerField()
    created_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_citation'
        managed = False


class DictCorpus(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    region_id = models.ForeignKey('DictRegion', db_column='region_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    speaker_id = models.ForeignKey('DictSpeaker', db_column='speaker_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    recorded_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey('DictUser', db_column='recorded_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    audio_url = models.TextField()
    duration_seconds = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    text_t = models.TextField()
    text_s = models.TextField()
    text_t_status = models.TextField()
    text_s_status = models.TextField()
    ipa = models.TextField(null=True, blank=True)
    translation_t = models.TextField()
    translation_s = models.TextField()
    time_start_ms = models.IntegerField(null=True, blank=True)
    time_end_ms = models.IntegerField(null=True, blank=True)
    segments = models.JSONField()
    license_status = models.TextField()
    consent_note = models.TextField(null=True, blank=True)
    source_type = models.TextField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_corpus'
        managed = False


class DictCorpusCharacter(models.Model):
    corpus_id = models.ForeignKey('DictCorpus', db_column='corpus_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    character_id = models.ForeignKey('DictCharacter', db_column='character_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)

    class Meta:
        db_table = 'dict_corpus_character'
        managed = False


class DictPronCorpus(models.Model):
    pron_id = models.ForeignKey('DictPron', db_column='pron_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    corpus_id = models.ForeignKey('DictCorpus', db_column='corpus_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    time_start_ms = models.IntegerField(null=True, blank=True)
    time_end_ms = models.IntegerField(null=True, blank=True)
    is_primary = models.BooleanField()
    sort_order = models.IntegerField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_pron_corpus'
        managed = False


class DictSourceAttachment(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    target_type = models.TextField()
    target_id = models.BigIntegerField()
    file_name = models.TextField()
    storage_key = models.TextField()
    mime_type = models.TextField(null=True, blank=True)
    caption_t = models.TextField(null=True, blank=True)
    caption_s = models.TextField(null=True, blank=True)
    sort_order = models.IntegerField()
    created_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_source_attachment'
        managed = False


class DictCorpusAnnotation(models.Model):
    id = models.BigAutoField(primary_key=True)
    corpus_id = models.ForeignKey('DictCorpus', db_column='corpus_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    layer = models.TextField()
    target_type = models.TextField(null=True, blank=True)
    target_id = models.BigIntegerField(null=True, blank=True)
    value = models.JSONField()
    start_ms = models.IntegerField(null=True, blank=True)
    end_ms = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField()
    created_by = models.ForeignKey('DictUser', db_column='created_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)

    class Meta:
        db_table = 'dict_corpus_annotation'
        managed = False


class DictContributorWork(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    user_id = models.ForeignKey('DictUser', db_column='user_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    work_type = models.TextField()
    unit = models.TextField()
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    equivalent_hours = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    ref_type = models.TextField(null=True, blank=True)
    ref_id = models.BigIntegerField(null=True, blank=True)
    occurred_at = models.DateTimeField()
    is_reported = models.BooleanField()
    confirmed_by = models.ForeignKey('DictUser', db_column='confirmed_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_contributor_work'
        managed = False


class DictPayout(models.Model):
    id = models.BigAutoField(primary_key=True)
    user_id = models.ForeignKey('DictUser', db_column='user_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    period_start = models.DateField()
    period_end = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.TextField()
    status = models.TextField()
    note = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_payout'
        managed = False


class DictOutputProfile(models.Model):
    id = models.BigAutoField(primary_key=True)
    dictionary_id = models.ForeignKey('DictDictionary', db_column='dictionary_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    collection_id = models.ForeignKey('DictCollection', db_column='collection_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    name = models.TextField()
    template = models.TextField()
    filters = models.JSONField()
    params = models.JSONField()
    is_shared = models.BooleanField()
    share_token = models.TextField(null=True, blank=True)
    owner_id = models.ForeignKey('DictUser', db_column='owner_id', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_output_profile'
        managed = False


class DictOutputRecord(models.Model):
    id = models.BigAutoField(primary_key=True)
    profile_id = models.ForeignKey('DictOutputProfile', db_column='profile_id', on_delete=models.DO_NOTHING, related_name='+', null=False, blank=False)
    item_count = models.IntegerField()
    file_url = models.TextField(null=True, blank=True)
    generated_by = models.ForeignKey('DictUser', db_column='generated_by', on_delete=models.DO_NOTHING, related_name='+', null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'dict_output_record'
        managed = False

