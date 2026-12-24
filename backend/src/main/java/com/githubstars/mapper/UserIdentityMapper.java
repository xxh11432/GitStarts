package com.githubstars.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.githubstars.entity.UserIdentity;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;

@Mapper
public interface UserIdentityMapper extends BaseMapper<UserIdentity> {
    @Select("""
            SELECT user_id FROM user_identities
            WHERE provider = #{provider} AND issuer = #{issuer} AND provider_uid = #{uid}
            """)
    Long owner(@Param("provider") String provider, @Param("issuer") String issuer,
               @Param("uid") String uid);

    @Select("SELECT provider FROM user_identities WHERE user_id = #{userId}")
    List<String> providers(@Param("userId") Long userId);
}
