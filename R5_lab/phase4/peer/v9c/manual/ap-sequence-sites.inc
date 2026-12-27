/* Optional additional read-only 4.00 exposure sequence sites. Use in
 * place of other probes when capacity is limited. At the two sequence
 * sites W0 is the original model value before its store into the object.
 * av_sequence in ap-sites.inc reads the same field when switching modes.
 * iris_sequence here reads it on normal sequence_set_iris_drive calls.
 */
    {0x3193310,2,"iris_sequence",{0xb9001a60,0x97dc4f32}},
    {0x318b070,2,"iso_sequence",{0xb9002a60,0x97dc8d23}},
    {0x348e1a8,4,"iris_execute",{0xa9bd7bfd,0x910003fd,0xb9401401,0xb90023a1}},
