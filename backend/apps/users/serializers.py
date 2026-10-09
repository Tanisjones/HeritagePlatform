from rest_framework import serializers
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.utils.translation import gettext_lazy as _

from .models import User, UserProfile, UserRole
from apps.gamification.serializers import LevelSerializer
from apps.gamification.services import handle_registration, handle_profile_completion


# Roles that grant elevated authorization. Clients must never be able to
# self-assign these via registration or profile update — doing so is a
# privilege escalation. Only staff may grant them (through the admin or a
# staff-gated flow).
#
# Multi-city note: 'teacher' is still live authorization keyed off
# profile.role.slug, while curator/moderator ENFORCEMENT moved to per-city
# cities.CityRole assignments (see apps.users.permissions). The curator/
# moderator slugs stay blocked here anyway — defense in depth, and a profile
# label must not misleadingly claim a governance role it doesn't grant.
PRIVILEGED_ROLE_SLUGS = frozenset({"curator", "teacher", "moderator", "researcher"})


def _reject_privileged_role(role, *, requesting_user=None):
    """Raise ValidationError if ``role`` is privileged and the requesting user is
    not staff. ``requesting_user`` is None for anonymous flows (registration),
    where privileged roles are always rejected."""
    if role is None:
        return role
    if role.slug in PRIVILEGED_ROLE_SLUGS:
        is_staff = bool(getattr(requesting_user, "is_staff", False))
        if not is_staff:
            raise serializers.ValidationError(
                _('You are not allowed to assign the "%(role)s" role.')
                % {'role': role.slug}
            )
    return role


class UserRoleSerializer(serializers.ModelSerializer):
    """Serializer for UserRole model"""

    class Meta:
        model = UserRole
        fields = ['id', 'name', 'slug', 'description']
        read_only_fields = ['id']


class UserProfileSerializer(serializers.ModelSerializer):
    """Serializer for UserProfile model"""
    role = UserRoleSerializer(read_only=True)
    role_id = serializers.PrimaryKeyRelatedField(
        queryset=UserRole.objects.all(),
        source='role',
        write_only=True,
        required=False
    )
    level_info = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = UserProfile
        fields = [
            'display_name', 'avatar', 'bio', 'location',
            'preferred_language', 'role', 'role_id',
            'points', 'level', 'level_info', 'notification_preferences', 'interests',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['points', 'level', 'level_info', 'created_at', 'updated_at']

    def get_level_info(self, obj):
        from apps.gamification.models import Level

        level_obj = Level.objects.filter(number=obj.level).first()
        if not level_obj:
            return None
        return LevelSerializer(level_obj).data


class UserSerializer(serializers.ModelSerializer):
    """Serializer for User model with profile"""
    profile = UserProfileSerializer(read_only=True)
    city_roles = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id', 'email', 'username', 'first_name', 'last_name',
            'is_active', 'is_staff', 'date_joined', 'profile', 'city_roles', 'is_research_team_member'
        ]
        # is_staff: the SPA gates staff tools on it (it was never sent before).
        read_only_fields = ['id', 'date_joined', 'is_staff']

    is_research_team_member = serializers.SerializerMethodField()

    def get_is_research_team_member(self, obj):
        """Member of ≥1 study (any role) — the SPA links the team area for them."""
        return obj.study_memberships.exists()

    def get_city_roles(self, obj):
        """Per-city governance grants (curator/moderator), for the SPA to gate
        curator navigation and show which cities the user moderates."""
        return [
            {
                'city': {
                    'id': assignment.city_id,
                    'slug': assignment.city.slug,
                    'name': assignment.city.name,
                },
                'role': assignment.role,
            }
            for assignment in obj.city_roles.select_related('city').all()
        ]


class UserRegistrationSerializer(serializers.ModelSerializer):
    """Serializer for user registration"""
    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={'input_type': 'password'}
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )

    # Profile fields
    display_name = serializers.CharField(required=False, allow_blank=True)
    preferred_language = serializers.ChoiceField(
        choices=[('es', _('Spanish')), ('en', _('English'))],
        default='es'
    )
    role_id = serializers.PrimaryKeyRelatedField(
        queryset=UserRole.objects.all(),
        required=False,
        allow_null=True
    )

    class Meta:
        model = User
        fields = [
            'email', 'username', 'password', 'password_confirm',
            'first_name', 'last_name', 'display_name',
            'preferred_language', 'role_id'
        ]
        extra_kwargs = {
            'username': {'required': False},
            'first_name': {'required': False},
            'last_name': {'required': False},
        }

    def validate_role_id(self, value):
        """Block self-assignment of privileged roles at registration. A new,
        unauthenticated account may only pick a non-privileged role (or none)."""
        return _reject_privileged_role(value, requesting_user=None)

    def validate_email(self, value):
        # The never-deliverable .invalid TLD (RFC 2606) is reserved for system
        # accounts (the deleted-account placeholder).
        domain = str(value).rsplit('@', 1)[-1].lower()
        if domain == 'invalid' or domain.endswith('.invalid'):
            raise serializers.ValidationError('Usa una dirección de correo real.')
        return value

    def validate(self, attrs):
        """Validate password matching"""
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({
                'password_confirm': _('Passwords do not match.')
            })
        return attrs

    def create(self, validated_data):
        """Create user and profile"""
        # Remove password confirmation and profile fields
        validated_data.pop('password_confirm')
        display_name = validated_data.pop('display_name', '')
        preferred_language = validated_data.pop('preferred_language', 'es')
        role = validated_data.pop('role_id', None)

        # Extract email and password
        email = validated_data.pop('email')
        password = validated_data.pop('password')
        username = validated_data.pop('username', None)

        # Create user (username can be None since it's optional)
        user = User.objects.create_user(
            email=email,
            password=password,
            username=username,
            **validated_data
        )

        # Create or update profile
        profile, _ = UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'display_name': display_name,
                'preferred_language': preferred_language,
                'role': role,
            }
        )

        handle_registration(user)
        handle_profile_completion(profile)

        return user


class LoginSerializer(serializers.Serializer):
    """Serializer for user login"""
    email = serializers.EmailField(required=True)
    password = serializers.CharField(
        required=True,
        write_only=True,
        style={'input_type': 'password'}
    )

    def validate(self, attrs):
        """Validate credentials and authenticate user"""
        email = attrs.get('email')
        password = attrs.get('password')

        if email and password:
            user = authenticate(
                request=self.context.get('request'),
                username=email,
                password=password
            )

            if not user:
                raise serializers.ValidationError(
                    _('Unable to log in with provided credentials.'),
                    code='authorization'
                )

            if not user.is_active:
                raise serializers.ValidationError(
                    _('User account is disabled.'),
                    code='authorization'
                )
        else:
            raise serializers.ValidationError(
                _('Must include "email" and "password".'),
                code='authorization'
            )

        attrs['user'] = user
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    """Serializer for password change"""
    old_password = serializers.CharField(
        required=True,
        write_only=True,
        style={'input_type': 'password'}
    )
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        validators=[validate_password],
        style={'input_type': 'password'}
    )
    new_password_confirm = serializers.CharField(
        required=True,
        write_only=True,
        style={'input_type': 'password'}
    )

    def validate(self, attrs):
        """Validate passwords"""
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError({
                'new_password_confirm': _('Passwords do not match.')
            })
        return attrs

    def validate_old_password(self, value):
        """Validate old password"""
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError(
                _('Old password is incorrect.')
            )
        return value


class UserProfileUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating user profile"""
    role_id = serializers.PrimaryKeyRelatedField(
        queryset=UserRole.objects.all(),
        source='role',
        required=False,
        allow_null=True
    )

    # Allow updating user fields too
    first_name = serializers.CharField(source='user.first_name', required=False)
    last_name = serializers.CharField(source='user.last_name', required=False)

    class Meta:
        model = UserProfile
        fields = [
            'display_name', 'avatar', 'bio', 'location',
            'preferred_language', 'role_id', 'notification_preferences', 'interests',
            'first_name', 'last_name'
        ]

    def validate_avatar(self, value):
        # Avatars lose their EXIF too (privacy notice), like every image.
        if value:
            from apps.heritage.imaging import sanitize_uploaded_image
            return sanitize_uploaded_image(value)
        return value

    def validate_role_id(self, value):
        """Only staff may change a profile to a privileged role. Ordinary users
        editing their own profile cannot escalate themselves to curator/teacher/
        moderator (the permission classes trust profile.role.slug)."""
        requesting_user = getattr(self.context.get('request'), 'user', None)
        return _reject_privileged_role(value, requesting_user=requesting_user)

    def update(self, instance, validated_data):
        """Update profile and user fields"""
        # Extract user fields
        user_data = validated_data.pop('user', {})

        # Update user fields
        for attr, value in user_data.items():
            setattr(instance.user, attr, value)
        instance.user.save()

        # Update profile fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        handle_profile_completion(instance)

        return instance
